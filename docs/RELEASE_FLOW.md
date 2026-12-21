# Release flow and validation evidence (Release Flow tab)

Two operating modes on one delivery platform:

| | Sustaining existing products | Cross-product releases |
|---|---|---|
| Mode | **Kanban flow**: continuous, pull-based | **PI release train**: 12-week PIs, release on demand (at least once per PI) |
| Managed by | throughput, cycle-time service level (85th percentile), WIP | PI objectives, predictability, dependencies, release readiness |
| How code lands | small PRs merged to main daily, behind feature flags | the same: teams merge to main daily; the release candidate is code complete at the end of iteration 5 and is released as soon as its gates pass |
| Release decision | switch the flag when ready | go / no-go at PI end, on the readiness checks |

**PI shape (SAFe):** 12 weeks = five two-week development iterations + one Innovation &
Planning (IP) iteration. The IP iteration is for innovation, inspect & adapt and PI planning. It
is not a hardening phase: SAFe calls "using IP for hardening" a failure pattern. EngineeringPulse tracks
the days of IP spent stabilising the release candidate so it can be driven to zero.

The anti-pattern this replaces: long-lived team branches merged at the end of the PI. That is where
integration pain, slipped releases and a high change fail rate come from. "Develop on cadence,
release on demand" (SAFe).

![Release Flow tab](screenshots/14-release-flow.png)

## Promotion pipeline

One build artifact is promoted Build → QA → Staging → Production; nothing is rebuilt per
environment. Every stage has automated gates (`[release] stages` in the config): tests, SAST,
dependency scan, regression, operational qualification (OQ), requirement-to-test trace,
performance qualification (PQ), security review of PHI-touching changes, release notes, QA
approval by Part 11 e-signature, change record, canary health. Each gate result is kept.

## Validation evidence pack (GxP / computerized system validation)

Because every gate result is kept, the validation package assembles itself. For each release:

- **Traceability matrix**: requirement (committed PI objective) → user stories → pull requests
  with an independent reviewer (and AI review) → unit, OQ and PQ tests → QA approval with
  e-signature. Trace status per requirement: complete, in progress, gap.
- **Deviations** found during execution, with resolution.
- **Validation Summary Report**: download as Markdown from the tab, or
  `GET /release/{version}/evidence.md` (JSON: `/release/{version}/evidence`).
- **Effort**: hours to assemble the pack by hand (`validation_doc_hours_by_hand`, 320 h) vs
  with the pipeline assembling `evidence_automated` of it.

Release readiness for the next release (`/release/flow` → `readiness`) checks: PI objectives
accepted, late or missed dependencies, requirements fully traced, open deviations, open
Sev1/Sev2 incidents, pipeline stages passed, QA approvals. The Release go/no-go agent on the
Evaluation tab is graded against the same kind of policy.

## How to play it with a CDO (talk track)

1. "Legacy products don't need a release-train ceremony. Sustaining runs on Kanban: fixes flow
   daily behind flags, and we manage it by cycle time and cost per item." (Investment Mix shows
   the cost; this tab shows the flow.)
2. "Cross-product releases do need coordination. They ride the PI train, but nobody merges at
   the end of the PI. Main is always releasable; the release is a decision, not an integration
   event. Develop on cadence, release on demand."
3. "In a validated environment the bottleneck is documentation. Here the evidence is a
   by-product of the pipeline: every requirement traced to reviewed code, passing OQ/PQ tests
   and a signed approval. Assembling a release package went from ~320 hours by hand to a few
   dozen." Download the report and show the matrix.
4. "A year ago the release candidate needed 8 days of stabilisation in the IP iteration and
   shipped after the PI ended. Now it's under a day, releases land 3 days after code complete,
   and the IP iteration is back to what SAFe intends: innovation and planning. Escaped defects
   fell because the gates run on every merge, not at the end."
5. If asked about SAFe itself: lead with outcomes. Predictability counts stretch objectives the
   SAFe way (all value delivered ÷ committed plan); 80–100% is healthy.

## Where the data comes from, and what to confirm

| Data | Production source |
|---|---|
| Sustaining flow | Jira (created → resolved of sustaining items) |
| Releases, cut and release dates | Git tags / GitHub releases, Jira fix versions |
| Gate results and durations | CI (GitHub Actions job results, test reports) |
| Requirements, stories | Jira Align / Jira (PI objectives, issue links) |
| Pull requests, reviewers | GitHub |
| Approvals | the e-signature system (e.g. DocuSign Part 11, Veeva, MasterControl) |

Honesty notes: until those are connected, releases and evidence are derived from the stored PI
objectives and Jira items. Story keys are real rows in the EngineeringPulse database; PR numbers,
author/reviewer ids, test counts and approval timestamps are generated deterministically, and
every `[release]` value in `config/business_metrics.toml` is `[est]` (IP stabilisation days, stage
hours, 320 h by hand, evidence automation, escaped defects, first-pass gate rate). Confirm them
with QA/RA before presenting numbers as measured. EngineeringPulse is not itself a validated system; the
report format should be agreed with your QA/validation lead.
