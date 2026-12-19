# Code Flow: faster, without breaking more?

Screen: **Software factory → Code Flow** (`#/codeflow`). API: `GET /insights/code-flow?range&team`.

## Why this screen exists
DORA's 2024 and 2025 reports found that AI adoption tends to raise throughput **and**
instability together: more code, bigger batches, review that can't keep up. A CDO will ask
whether that happened here. This screen answers with data, month by month, and shows what
fixed it.

## What it shows
1. **Verdict.** January baseline vs the selected range for three speed measures (deploys per
   week, lead time, time to first review) and three stability measures (change fail rate, PR
   rework rate, median PR size). "Faster" = at least 2 of 3 speed measures improved.
   "Breaking more" = change fail rate got worse, or 2 of 3 stability measures did. Changes
   within 2% count as flat.
2. **Small multiples** (one axis each, never dual-axis): AI-assisted share of PRs, change fail
   rate, rework within 21 days, median PR size for AI-assisted vs other PRs.
3. **Guardrails** from config, with the month each landed.
4. **AI-assisted vs without AI** for the selected range.
5. **PR flow**: cycle time from first commit to production split into coding (first commit →
   PR opened), waiting for review (opened → first review), review (first review → merged) and
   merge to production. The split is the mean share of each stage × the median cycle time, so
   the stages add up to the median.
6. **PR size vs quality** buckets (XS < 50, S < 200, M < 400, L < 1000, XL lines changed).
7. **Latest pull requests** in production.

## Definitions
| Metric | Definition |
|---|---|
| Change fail rate | DORA: production deploys that caused a failure ÷ production deploys |
| PR "caused a failure" | The PR in a failed deploy that the incident was traced to |
| Rework rate | PRs fixed again by a follow-up PR within `rework_days` (21) ÷ PRs |
| PR size | additions + deletions |
| Time to first review | PR opened → first review submitted (median; p75 shown too) |
| PR cycle time | first commit → deployed to production (median) |

DORA's own fifth metric, *deployment rework rate* (unplanned deploys ÷ deploys), is in the
`/ops/dora` response as `deployment_rework_rate`.

## Where the numbers come from
- `pull_requests` table. In production: GitHub pull request, review and deployment events
  (a webhook or a nightly sync). AI-assisted = the PR has the `ai-assisted` label or a
  `Co-Authored-By: Claude` trailer.
- The 12-month history creates the PRs each history deploy shipped, following
  `[engineering.pr_flow]` in `config/business_metrics.toml`. All values there are **[est]**
  (METRICS_CONFIG.md row 29). The AI factors by month encode the "worse first, then guardrails"
  storyline; replace them with what your repositories show.
- After changing the config, run `python scripts\demo\seed_demo.py` again.

## Talk track (90 seconds)
"Yes, at first we were faster **and** breaking more. In February and March, AI-assisted PRs
were nearly twice the size of the rest and change fail rate peaked at 23%. We put four
guardrails in: CLAUDE.md rules with test-first fixes, Claude reviewing every PR in CI, a
400-line PR budget, and a first-review SLO. Since then change fail rate is below the baseline,
PRs are smaller than before AI, and the biggest delay in our flow, PRs waiting two days for a
reviewer, is down to about half a day. AI did not fix the waiting. The review SLO did."
