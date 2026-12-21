# Metrics config: what to confirm before you present

Every business and engineering number on the EngineeringPulse screens comes from one file:
**`config/business_metrics.toml`**. This page lists which values are estimates you must
replace or confirm, where the real number lives, and how to answer "how did you measure
that?".

**To apply a change:** edit the file, restart the API, run `python scripts/demo/seed_demo.py`
again (it reloads the 12-month history), refresh the browser.

## Source tags in the file

| Tag | Meaning | Action |
|---|---|---|
| `[site]` | Published on cirventis.com or helixvm.com | Keep; quote the page if asked |
| `[ind]` | Industry benchmark (DORA, DX, Anthropic price list) | Keep; cite the source below |
| `[est]` | Planning estimate | **Replace with Cirventis actuals, or be ready to call it a planning estimate** |

## How the numbers move

Each metric has a `start` (the baseline month, January 2026) and an `end` (the latest month).
Months in between follow a curve in `[curves]`: 0 = start value, 1 = end value, negative =
worse than the start. That is how the J-curve dip in January and February appears.
Filters split volumes by the `share` fields (region, segment, condition, channel, payer,
visit type, team), so every dropdown changes the numbers.

## Checklist: replace or confirm (in priority order)

The first block is what a Chief Digital Officer is most likely to probe.

| # | Value (file section) | Default | Where the real number lives | How it's measured |
|---|---|---|---|---|
| 1 | `[curves] milestones` (dates, titles) | Jan baseline + Wave 1, May/Sep training waves, Mar payback | Your training calendar | Line each wave up with the month it happened |
| 2 | `[curves] ai_adoption` | 12% → 93% | Claude Code admin console / seat report | Share of engineers with ≥1 session that week (DX "weekly active") |
| 3 | `[engineering] loaded_hourly_rate_usd` | $95 | Finance | Salary + benefits + overhead ÷ 1,800 h |
| 4 | `[engineering] ai_spend_per_active_engineer_month_usd` | $200 | Anthropic / AWS invoices | Seats + API usage ÷ active engineers |
| 5 | `[engineering.ai] skills` manual and assisted minutes | per skill | Time 10 real tickets per skill, with and without Claude | DX "time saved per task"; median, not mean |
| 6 | `[engineering.ai] ai_attribution_share` | 15% | Agree with Finance | Share of revenue growth credited to engineering speed (business lens only) |
| 7 | `[engineering] teams` (names, headcount, Jira keys) | 5 teams, 14 engineers | HRIS / Jira | Engineers on each team today |
| 8 | `[engineering.delivery] deploys_per_week` | 3 → 12 | CI (GitHub Actions) | Production deploys ÷ weeks (DORA) |
| 9 | `[engineering.delivery] lead_time_hours` | 190 → 20 | Git + CI | Median first commit → production (DORA) |
| 10 | `[engineering.delivery] recovery_hours` | 15 → 2.2 | Incident tool | Median incident open → resolved (DORA) |
| 11 | `[curves] change_fail_rate` | 17% → 21% (Feb) → 8% | Incidents linked to deploys | Failed deploys ÷ deploys (DORA) |
| 12 | `[engineering.delivery] work_items_per_week`, `feature_lead_days`, `bug_turnaround_hours` | see file | Jira created/resolved timestamps | Median per item type |
| 13 | `[b2b] partner_onboarding_days` | 36 → 12 | CRM contract date → first live order | Median per partner |
| 14 | `[b2b] referrals_per_month`, `first_pass_approval`, `documentation_rework`, `referral_to_order_hours` | see file | Marketplace order DB | Monthly counts and medians |
| 15 | `[b2b] revenue_per_order_usd` | $38 | Finance | Platform revenue ÷ signed orders |
| 16 | `[b2b] segments` shares and partner counts | DME 36%… | Partner list | Orders by partner type |
| 17 | `[b2c] checkins_per_month`, `time_to_treatment_min`, `csat`, `repeat_patient_rate` | see file | HelixVM analytics | Monthly counts, median minutes check-in → care plan |
| 18 | `[b2c] revenue_per_visit_usd` | $49 | Finance | Visit revenue ÷ completed visits |
| 19 | `[b2c] conditions`, `channels`, `payers`, `visit_types` shares | see file | HelixVM analytics | Share of completed visits |
| 20 | `[providers] active_physicians`, `chart_prep_minutes`, `soap_note_ready_rate`, `after_hours_share` | see file | Cirventis Doctor | Monthly |
| 21 | `[providers] encounters_per_physician_hour`, `admin_staff_per_1k_encounters` | 2× and −50% | cirventis.com claims | `[site]`; confirm the start/end values behind them |
| 22 | `[organization] regions` shares, `cloud_region`, `measurement_start` | see file | Ops | |
| 23 | `[engineering.investment] sustaining_item_share`, `sustaining_mix`, `new_mix` | 66% → 55% of items | Jira (issue type + labels) | Share of resolved items per type |
| 24 | `[engineering.investment] effort_hours` per kind | see file | Jira time tracking | Median logged hours per item kind |
| 25 | `[engineering.investment] sustaining_cfr_factor`, `target_sustaining_capacity` | 1.2× → 0.95×, ≤ 40% | CI + incidents; leadership | Change fail rate by `change_type`; agreed target |
| 26 | `[engineering.pi]` PI shape, predictability, dependencies, objective titles | 12-week PIs; 66% → 92% | Jira Align / Jira Plans | BV achieved by all objectives (incl. stretch) ÷ planned BV of committed objectives |
| 27 | `[release]` IP stabilisation days, stage hours, escaped defects, first-pass gates | 8 → 0.5 d etc. | Git tags, CI, defect tracker | Per release |
| 28 | `[release] validation_doc_hours_by_hand`, `evidence_automated` | 320 h; 15% → 95% | QA / validation lead | Hours to assemble one release's validation package |
| 29 | `[engineering.pr_flow]` PRs per deploy, PR size, stage shares, rework, AI factors, guardrails | 6 → 3 PRs/deploy; 240 → 150 lines; pickup 36% → 15% | GitHub pull requests + reviews (live view on Code Flow reads them) | Medians from your repos; AI factors from PRs labelled or trailer-tagged as AI-assisted |
| 30 | `[governance]` owners, model approvals, review dates, review cycle | Roles, not names; Claude approved, others pilot | AI governance board | Put the accountable person's name next to each role; approvals and review dates from your board minutes |
| 31 | `[uptime]` SLOs, internal services, severity impact shares, probe URLs | 99.9% / 99.5%; sev2 = 25% of users | SRE; PagerDuty / Opsgenie | Impact share per severity from your incident reviews; probes = your public health URLs |
| 32 | `[observability] detection_minutes`, `services` coverage, `traces_cover`, `slo_cover` | 55 → 6 min; 5 services | SRE + each team | MTTD from incident timestamps; coverage confirmed per service (the API row is checked live) |
| 33 | `[tooling]` tools, status, seat prices, API spend, activity curves | Claude Code standard; Copilot $19 [est]; Codex $30 [est]; Bedrock $640/mo [est] | Vendor invoices, AWS bill, SSO / licence admin | Seats and prices from invoices; Claude Code cost uses `ai_spend_per_active_engineer_month_usd` so it matches Business Value |

## The value model (what the J-curve adds up)

For each month:

- **Gross value** = hours saved × loaded hourly rate. Hours saved = Claude Code skill runs ×
  (manual − assisted minutes), scaled by `engineering_impact` (people get faster over time).
- **AI spend** = active engineers × monthly spend per engineer.
- **Training cost** = milestone `training_hours` × engineers × hourly rate.
- **Net** = gross − AI spend − training. The J-curve is the running total of net.
- **Business lens** (dropdown) also adds `ai_attribution_share` × revenue growth above the
  baseline month. Show it only after Finance has agreed the share.
- **Run-rate** uses the last full month × 12. ROI = gross ÷ (AI spend + training).

With the defaults: cumulative net bottoms out around −$7k in February, turns positive
in March (payback in month 3, the bar a PE owner expects), ends the year around +$155k
(4.3× return on AI tools + training), and the run-rate is about $333k a year at 12×
ROI. Change any input and every screen follows.

## How to answer "how did you measure that?"

- **Utilization, impact, cost**: the DX AI Measurement Framework (getdx.com). Utilization =
  weekly active users; impact = time saved per engineer per week (DX benchmark: about 3.9 h,
  4.7 h for daily users); cost = spend vs value.
- **Delivery**: DORA four keys from CI, Git and the incident tool, tiered with the DORA 2024
  performance clusters (dora.dev). The DORA 2025 report found AI raises throughput first and
  instability with it; the February change-fail bump and the guardrails in Wave 1 tell
  exactly that story.
- **Attribution**: the `UserPromptSubmit` hook records every skill run with engineer and Jira
  key (`POST /ops/value/events`), so assisted and non-assisted items can be compared.
- **Business outcomes** come from the systems of record (Marketplace order DB, HelixVM
  analytics, CRM), never from the engineering data.

## Agent factory numbers

The Agent Trace tab shows only real runs. Tokens and cost come from the model's usage
report on each call, priced with `[agents] prices` (Anthropic and OpenAI list prices; check
claude.com/pricing and developers.openai.com/api/docs/pricing). Ollama runs cost $0 per token.
Nothing on that tab comes from the estimates above, except:

- `[est]` Bedrock on-demand rates for Llama 4 Maverick ($0.24 / $0.97 per M tokens) and Nova 2
  Lite ($0.30 / $2.50). Confirm them on aws.amazon.com/bedrock/pricing for your region. Claude on
  Bedrock is priced at Anthropic list price; check your AWS bill.

## Evaluation datasets

The Evaluation tab shows only real eval runs. Its golden labels live in `evals/datasets/*.json`,
not in this file. Code cases quote this repository; story, alert, release and report texts
were written for EngineeringPulse, and the labels (including the human grades in judge-calibration)
were set by the author. Replace or confirm them before calling a score measured; see
[EVALUATION.md](EVALUATION.md).
