"""How a golden case is scored, and the metrics over a run.

Binary fields: each case is a true positive, false positive, false negative or true negative
against the dataset's positive class. Multi-label fields: every (case, label) pair is one such
decision. Choice fields: right or wrong, scored only on cases where they apply. A case that
errored (timeout, unparseable answer) counts as wrong: a false negative if the truth was
positive, otherwise a false positive. Nothing is dropped to flatter the numbers.
"""

from typing import Any

from app.evals.datasets import labels_for

MEANING = {
    "TP": "correctly flagged {pos}",
    "TN": "correctly answered {neg}",
    "FP": "false alarm: answered {pos}, truth is {neg}",
    "FN": "missed: answered {neg}, truth is {pos}",
}


def _applies(field: dict[str, Any], expected: dict[str, Any]) -> bool:
    cond = field.get("scored_when") or {}
    return all(expected.get(k) == v for k, v in cond.items())


def score_case(
    dataset: dict[str, Any], case: dict[str, Any], answer: dict[str, Any] | None
) -> dict[str, Any]:
    """Outcome per field with a plain-language reason. answer None = the call failed."""
    expected = case["expected"]
    fields: dict[str, Any] = {}
    correct = True
    for f in dataset["fields"]:
        name, exp = f["name"], expected.get(f["name"])
        got = None if answer is None else answer.get(name)
        if f["type"] == "binary":
            pos = f["positive"]
            neg = next(lbl for lbl in f["labels"] if lbl != pos)
            # An error counts as the wrong answer.
            got_pos = exp != pos if got is None else got == pos
            exp_pos = exp == pos
            outcome = ("T" if got_pos == exp_pos else "F") + ("P" if got_pos else "N")
            ok = outcome in ("TP", "TN")
            why = MEANING[outcome].format(pos=pos, neg=neg)
            if got is None:
                why = "no valid answer, counted as wrong: " + why
            fields[name] = {
                "type": "binary",
                "expected": exp,
                "got": got,
                "outcome": outcome,
                "correct": ok,
                "why": why,
            }
        elif f["type"] == "choice":
            if not _applies(f, expected):
                fields[name] = {
                    "type": "choice",
                    "expected": exp,
                    "got": got,
                    "scored": False,
                    "correct": None,
                    "why": "not scored on this case",
                }
                continue
            ok = got == exp
            fields[name] = {
                "type": "choice",
                "expected": exp,
                "got": got,
                "scored": True,
                "correct": ok,
                "why": "right" if ok else f"expected {exp}, answered {got}",
            }
        else:  # multilabel
            labels = labels_for(f, case)
            e = set(exp or [])
            g = set(got or []) & set(labels) if got is not None else set(labels) - e
            tp, fp, fn = sorted(e & g), sorted(g - e), sorted(e - g)
            tn = sorted(set(labels) - e - g)
            ok = not fp and not fn
            parts = []
            if fp:
                parts.append("false alarms: " + ", ".join(fp))
            if fn:
                parts.append("missed: " + ", ".join(fn))
            why = "; ".join(parts) or "all labels right"
            if got is None:
                why = "no valid answer, counted as wrong: " + why
            fields[name] = {
                "type": "multilabel",
                "expected": sorted(e),
                "got": got,
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "tn": tn,
                "correct": ok,
                "why": why,
            }
        if fields[name]["correct"] is False:
            correct = False
    return {"fields": fields, "correct": correct}


def _ratio(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def confusion_metrics(tp: int, fp: int, fn: int, tn: int) -> dict[str, Any]:
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = (
        round(2 * precision * recall / (precision + recall), 4)
        if precision is not None and recall is not None and (precision + recall) > 0
        else (0.0 if (tp + fp + fn) else None)
    )
    n = tp + fp + fn + tn
    # Cohen's kappa: agreement with the golden labels beyond chance.
    po = (tp + tn) / n if n else None
    pe = ((tp + fp) * (tp + fn) + (fn + tn) * (fp + tn)) / (n * n) if n else None
    kappa = round((po - pe) / (1 - pe), 4) if po is not None and pe is not None and pe < 1 else None
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "specificity": _ratio(tn, tn + fp),
        "accuracy": _ratio(tp + tn, n),
        "kappa": kappa,
    }


def aggregate(dataset: dict[str, Any], scored: list[dict[str, Any]]) -> dict[str, Any]:
    """Metrics for a run from its scored cases (all cases of the dataset)."""
    primary = next(f for f in dataset["fields"] if f.get("primary"))
    out: dict[str, Any] = {"primary_field": primary["name"], "positive": primary.get("positive")}
    tp = fp = fn = tn = 0
    for s in scored:
        r = s["fields"][primary["name"]]
        if primary["type"] == "binary":
            tp += r["outcome"] == "TP"
            fp += r["outcome"] == "FP"
            fn += r["outcome"] == "FN"
            tn += r["outcome"] == "TN"
        else:
            tp, fp, fn, tn = (
                tp + len(r["tp"]),
                fp + len(r["fp"]),
                fn + len(r["fn"]),
                tn + len(r["tn"]),
            )
    out.update(confusion_metrics(tp, fp, fn, tn))
    if primary["type"] == "multilabel":
        out["unit"] = "label decisions"
    else:
        out["unit"] = "cases"
    out["cases"] = len(scored)
    out["cases_correct"] = sum(s["correct"] for s in scored)
    out["case_accuracy"] = _ratio(out["cases_correct"], len(scored))
    secondary = {}
    for f in dataset["fields"]:
        if f["type"] != "choice":
            continue
        rows = [s["fields"][f["name"]] for s in scored if s["fields"][f["name"]].get("scored")]
        right = sum(1 for r in rows if r["correct"])
        secondary[f["name"]] = {
            "scored": len(rows),
            "correct": right,
            "accuracy": _ratio(right, len(rows)),
            "help": f.get("help", ""),
        }
    out["secondary"] = secondary
    return out
