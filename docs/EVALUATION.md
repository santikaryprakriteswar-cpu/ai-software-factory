# Evaluation: golden datasets (Evaluation tab)

Every agent role in the factory is graded against a **golden dataset**: a versioned set of
cases with known right answers, built from real Cirventis and HelixVM work. One model answers
every case, a deterministic scorer compares the answer with the golden label, and the result is
reported as a confusion matrix with **precision, recall, F1, specificity, accuracy and Cohen's
kappa**. Every case is traced: the exact prompt, the model's structured answer, the raw output,
the expected answer and a sentence saying why it scored as it did.

![Evaluation tab](screenshots/12-evaluation.png)

## The six datasets (`evals/datasets/*.json`)

| Dataset | Agent role | Cases | Positive class | What it checks |
|---|---|---|---|---|
| Bug localization | Developer | 12 | `bug` | Does the report show a real bug in the code quoted (from this repo), and which function holds it? Half the reports describe correct behaviour, so false alarms are measured. |
| Release go / no-go | CI / DevOps | 14 | `block` | Applies the written 6-rule Cirventis release policy (red CI, open Sev1/Sev2, error-budget burn, PHI changes without security review, clinical rule changes without tests, payer-integration freeze) to release candidates. |
| Incident triage | SRE | 12 | `incident` | Is this alert a real incident, and which service team owns it (intake, eligibility, scheduling, insurance verification, partner integrations, video)? |
| Story readiness | Requirements | 10 | each missing section | Multilabel Definition of Ready check on Jira stories: acceptance criteria, edge cases, PHI handling, success metric, dependencies. |
| Test gap detection | Test (QA) | 4 | each uncovered behaviour | Given a module and its real existing tests, which listed behaviours have no test? |
| Judge calibration | Evaluator (LLM-as-judge) | 10 | `pass` | Agent reports with human pass/fail grades. Measures whether the judge that drives the agent loop agrees with people. |

Each file holds the instructions given to the model, the fields to answer, and per case: input,
expected answer, and the rationale for that answer. The tab shows all of it. The version and a
sha256 hash of the file are stamped on every run, so a result always points to the exact
dataset it was graded on.

## How scoring works (`apps/api/app/evals/scoring.py`)

- **Binary fields**: TP / FP / FN / TN against the dataset's positive class.
- **Choice fields** (e.g. which function, which team): scored only where they apply (only on
  real bugs, only on real incidents) and reported as their own accuracy.
- **Multilabel fields**: each label is a yes/no decision, so the matrix counts labels, not cases.
- **Errors and timeouts count as wrong** (a missed positive or a false alarm). Nothing is dropped.
- Precision = TP/(TP+FP), recall = TP/(TP+FN), F1 = harmonic mean, specificity = TN/(TN+FP),
  kappa = agreement beyond chance (above 0.8 is strong).

The model answers with structured output (a JSON schema built per case, so it can only pick
allowed labels). Models without native structured output use the same JSON-in-prompt fallback as
the agent factory.

## Running it

Evaluation tab → pick a dataset → pick provider and model → **Evaluate on …** (or all six).
API: `POST /evals/runs {"dataset": "release-gate" | "all", "provider": "...", "model": "..."}`,
then `GET /evals/runs/{id}` for the full trace and `GET /evals/leaderboard` to compare models.
Runs are stored in `eval_runs` / `eval_cases`. Cost is priced with `[agents] prices`.
A full pass over all six datasets is 62 model calls (cents on Haiku 5.5 or GPT-6 Luna).

## Adding a dataset

Drop a JSON file in `evals/datasets/` with the same shape (id, title, agent, version,
instructions, fields, cases). It is validated on load (every expected label must be allowed)
and appears on the tab without a restart.

## What to say about where the cases come from (honesty note)

- The **code** in bug-localization and test-gaps is quoted from this repository, and the bugs
  are the real defects planted in it (HVM-1412 overlaps, HVM-1418 age_on, …).
- The **Jira story texts, alerts, release candidates and agent reports** were written for
  EngineeringPulse, modeled on HelixVM and Cirventis Marketplace workflows. They are not exported from
  Cirventis' Jira, PagerDuty or CI.
- The **golden labels** (including the human pass/fail grades in judge calibration) were set by
  the author with a written rationale per case, not by a panel of Cirventis engineers.
- Before presenting a number as measured, replace or confirm: swap in real Jira stories and
  incidents (sanitised, no PHI), and have two engineers grade the judge-calibration reports.
  Bump `version` when you change a file; the hash changes on its own.
- The screenshot above was taken with a scripted grader to show layout; it is not a model result.

## Frozen snapshots

A golden case is a snapshot in time. When a case quotes code (BL-01 quotes
`scheduling.overlaps` with the back-to-back bug), the code as it was is kept in
`evals/snapshots/<case>/` and the test checks the quote against that copy, not against today's
code. Fixing the bug in the app therefore never breaks the dataset; to change a case, publish a
new dataset version instead.

