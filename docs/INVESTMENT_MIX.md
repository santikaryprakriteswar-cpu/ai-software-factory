# Investment mix: sustaining vs new (Investment Mix tab)

The question every portfolio with legacy products gets asked: how much engineering goes into
keeping existing products healthy, how much into building new ones, and is AI changing that
split? Both investment types get **the same scorecard**, so they can be compared directly:

| Group | Metrics |
|---|---|
| Capacity & cost | share of hands-on engineering hours, cost per month, cost per item, hours per item |
| Velocity | items delivered per week, cycle time (Jira created → done) |
| DORA keys | deploys per week, change lead time, change fail rate, recovery time |
| AI | share of items with an AI-assisted PR, and engineer hours Claude Code gave back |

Plus a **SAFe Program Increment** rollup: 12-week PIs (five two-week iterations + an
Innovation & Planning iteration), PI objectives per team with planned vs actual business value,
**PI predictability** as SAFe defines it (business value achieved by all objectives, committed
and stretch, ÷ planned business value of committed objectives; can exceed 100%, and 80–100% is
the healthy band), and cross-team dependencies raised at PI
planning (on time, late, missed).

![Investment Mix tab](screenshots/13-investment.png)

## Where each number comes from

| Data | Production source | Classified as |
|---|---|---|
| Work items | Jira webhook (`/integrations/jira/webhook`) | Bug, or labels `upgrade` `tech-debt` `security` `dependency` `legacy` `ops` `sre` → **sustaining**; everything else → **new** |
| Hands-on hours | Jira time tracking (`timespent`) | Without time logged: the per-kind default in `[engineering.investment] effort_hours` |
| Deployments | CI: `POST /ops/deployments` with `change_type` = `new` or `sustaining` | |
| Incidents | `POST /ops/incidents` with the deployment id | inherits the deployment's type |
| Hours AI gave back | Claude Code skill runs (the same events as Business Value) | by skill category, `[engineering.investment] ai_categories` |
| PI objectives | Jira Align / Jira Plans (PI objectives, business value, dependencies) | `investment` = new or sustaining |

"Sustaining hours AI gave back" uses the same skill-run events as the Business Value screen, so
the two screens always agree: every hour saved is credited to exactly one investment type.

## The storyline in the defaults

- Baseline is the first Program Increment (PI 2026.1, 12 weeks), not a single month: one month
  holds too few deploys per type for a fair change fail or recovery rate. In PI 2026.1 about half
  of capacity went to sustaining, and legacy changes failed almost twice as often as new work
  (19% vs 11%, no regression tests on old code).
- AI does the reproduce-fix-test loop on defects, dependency upgrades and flaky tests, so
  sustaining gets cheaper and faster; capacity moves to new products and falls below the 40%
  sustaining target in most months from August.
- PI predictability rises from about 72% into the SAFe 80–100% band; dependency misses drop.

## How this maps to Cytel (talk track)

Cytel runs legacy statistical software that must be sustained and validated, builds new
products alongside it, and ships cross-product releases on the SAFe PI cadence. The same
scorecard answers their CDO's questions: what does sustaining cost us, is it shrinking, where did
the freed capacity go, and are PI commitments getting more predictable?

## Replace or confirm before calling it measured

All `[engineering.investment]` and `[engineering.pi]` values in `config/business_metrics.toml`
are `[est]`: item shares, per-kind effort hours, the sustaining change-fail factor, the 40%
target, PI predictability and dependency curves, and the PI objective titles. Point the Jira
webhook and CI at real data and the history loader is no longer needed.
