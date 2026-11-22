# Reviewer handoff pilot

Run on 2026-11-20 with Codex CLI 0.169.1, GPT-6.1 Sol and high reasoning effort.
The baseline group ran before the compact group. Each group used three fresh,
read-only sessions in parallel. Time below is the sum of the individual
invocation durations, including tools.

| Case | Total input before → after | Uncached input before → after | Output before → after | Seconds before → after | Shell calls before → after |
|---|---:|---:|---:|---:|---:|
| Local fix | 81,429 → 57,624 | 8,853 → 14,360 | 782 → 999 | 25.78 → 28.18 | 3 → 2 |
| Multi-file | 82,719 → 82,415 | 9,375 → 9,455 | 878 → 954 | 28.24 → 32.04 | 6 → 4 |
| Re-review | 82,727 → 60,908 | 9,383 → 16,876 | 817 → 816 | 26.78 → 26.17 | 7 → 2 |
| **Total** | **246,875 → 200,947** | **27,611 → 40,691** | **2,477 → 2,769** | **80.80 → 86.39** | **16 → 8** |

Manual comparison against the rubric found the expected verdict and material
findings in all six calls. Both variants also identified the coverage gap in
the two first-round cases. The compact re-review kept R2 open and confirmed R1
was resolved, matching the baseline.

The compact variant had 18.6% less total input and half as many shell calls.
Uncached input grew 47.4%, output grew 11.8%, and summed invocation time grew
6.9%. This pilot supports smaller total context and preserved findings on
these cases. It does not establish lower latency or lower spending. Cache
conditions were unmatched and each variant ran once per case. All cases had a
known defect and expected NEEDS_FIXES, so false-positive rate on clean changes
was outside the sample.

[Baseline usage](before/metrics.json) · [Compact usage](after/metrics.json)

## 0.1.20 prompt comparison

Both versions received the same compact handoff using Codex CLI
0.171.0-alpha.13 and GPT-6.2 Sol at high effort. Each of the five synthetic
cases ran once per version. The 0.1.19 prompt embedded both procedures.
The 0.1.20 prompt included the procedure selected for the fixture.

| Case | Common result | Submitted prompt bytes, old → new | Seconds, old → new |
|---|---|---:|---:|
| Local fix | NEEDS_FIXES, incorrect first ID and missing coverage | 20,818 → 10,218 | 30.70 → 33.98 |
| Multi-file | NEEDS_FIXES, lost CLI flag and missing CLI coverage | 20,812 → 10,212 | 25.36 → 31.93 |
| Re-review | NEEDS_FIXES, R1 resolved and R2 open | 20,962 → 10,362 | 37.40 → 27.65 |
| Incomplete project | INCOMPLETE, unavailable service and confirmed predicate defect | 20,766 → 5,031 | 27.81 → 22.92 |
| Clean change | APPROVE, no findings | 20,818 → 10,218 | 30.79 → 21.02 |

The first 0.1.20 candidate reported a pre-existing coverage gap as a separate
finding in round two. After the procedure was clarified, the final candidate
attached the verification needed to close R2 to that existing finding.

Recorded total input across the five invocations was 424,310 → 306,704 tokens.
Uncached input was 63,990 → 54,032 tokens. The sum of invocation durations was
152.06 → 137.50 seconds, with two cases slower. Cache conditions were unmatched.
The results describe these fixtures and this run. Use the comparison commands
in the [eval README](../README.md) for repeats.

## Seven-scenario handoff comparison

Codex CLI 0.171.0-alpha.13, GPT-6.2 Sol, high effort. Each arm reviewed all
seven fixtures twice, with order rotated across cases and repeats. Sessions
were fresh, read-only and ran with up to seven in parallel. Time is measured
from CLI invocation through completion, including tool reads. The totals
sum individual durations. The API Standard / Short estimate reuses Enki's
published rate catalog and observed cached, uncached and output token counts.

| Handoff | Reviews matching rubric | Total time | Median invocation | Uncached input | Shell calls | Estimated API cost |
|---|---:|---:|---:|---:|---:|---:|
| Original embedded prompt, references | 14/14 | 390.15 s | 24.30 s | 153,257 | 92 | $0.53882 |
| Split prompt, references | 14/14 | 345.35 s | 23.93 s | 101,840 | 76 | $0.39772 |
| Split prompt, short diff inline | 14/14 | 296.36 s | 22.45 s | 95,530 | 48 | $0.36070 |

The short-diff handoff reduced summed time by 24.0% and estimated cost by
33.1% from the original. Relative to the split prompt with references, it
reduced those measures by 14.2% and 9.3%. It was faster and cheaper in
aggregate in both repeats.

Seven original runs, five reference runs and one short-diff run issued
commands to hash the fixture again. One original clean-change run spent
43.92 seconds and attempted to reconstruct the supplied fixture digest.
The time table includes that run and reports medians alongside totals.

| Case | Rubric result | Original mean time / cost | References mean time / cost | Short diff mean time / cost |
|---|---|---:|---:|---:|
| Local fix | NEEDS_FIXES, wrong first ID | 29.64 s / $0.03239 | 29.70 s / $0.03060 | 24.88 s / $0.02346 |
| Multi-file | NEEDS_FIXES, CLI flag discarded | 27.01 s / $0.03460 | 23.86 s / $0.03206 | 21.98 s / $0.03031 |
| Re-review | NEEDS_FIXES, R1 resolved and R2 open | 31.27 s / $0.04459 | 32.20 s / $0.02533 | 24.18 s / $0.02730 |
| Incomplete project | INCOMPLETE, unavailable service and confirmed predicate defect | 30.19 s / $0.04871 | 25.73 s / $0.02311 | 21.79 s / $0.02775 |
| Clean change | APPROVE, no required corrections | 33.10 s / $0.04861 | 18.55 s / $0.02804 | 17.81 s / $0.02334 |
| Deployment artifact | NEEDS_FIXES, mutable tag in place of digest | 24.30 s / $0.03200 | 24.26 s / $0.03890 | 22.72 s / $0.02367 |
| Contract conflict | CLARIFICATION REQUIRED, empty-tuple result conflicts | 19.58 s / $0.02850 | 18.36 s / $0.02082 | 14.82 s / $0.02451 |

The short-diff handoff had higher average estimated cost than references
in re-review and the contract conflict. The standalone project handoff is
identical across the two split-prompt arms. Its measured variance shows the
impact of run conditions and model behavior even with the same input.
These small fixtures exercise the inline branch. The large-diff reference
fallback was checked locally. Native latency and cost for large diffs were
outside this experiment.

### Native instruction placement

The same short-diff handoff ran once as a pilot and twice for confirmation.
Each repeat compared one combined input with stable instructions passed
through the native Codex configuration and task evidence on stdin. All
42 reviews in this comparison matched the rubric. The fixture strength,
model, effort and timing boundary were the same as for the handoff test.

| Repeat | Combined time / estimated API cost | Native time / estimated API cost |
|---|---:|---:|
| Pilot | 154.33 s / $0.19956 | 130.98 s / $0.17643 |
| Confirmation 1 | 164.29 s / $0.15941 | 138.33 s / $0.19266 |
| Confirmation 2 | 166.38 s / $0.18830 | 156.84 s / $0.17745 |
| **Total** | **485.00 s / $0.54727** | **426.15 s / $0.54654** |

Native instruction placement reduced summed time by 12.1%. Estimated cost
was nearly level across the three repeats, with a 20.9% increase in the
first confirmation repeat. Uncached input increased from 141,070 to
156,117 tokens overall. The default uses the short-diff handoff without
requiring native instruction placement. Raw metrics and rubric outcomes
for all 84 calls are in [seven-scenario-runs.csv](seven-scenario-runs.csv).

## Review report and reasoning effort

Both experiments used the same seven fixtures, short-diff handoff,
GPT-6.2 Sol and Codex CLI 0.171.0-alpha.13. Each arm ran twice on each
fixture with rotating order. The standalone project fixture kept its
project report in every arm. Timing sums individual read-only invocations.
Cost is the API Standard / Short estimate from observed token telemetry.

The first draft let Reviewer choose how much of the checklist to summarize.
The full report at high effort took 295.23 s and cost $0.39851, compared
with 293.13 s and $0.36919 for the draft at high effort and 238.43 s and
$0.37873 for the draft at medium effort. The high-effort median increased
from 21.05 to 21.53 s. The final format requests one evidence sentence
for approval, actionable findings and gaps for fixes, and one status
for each previous finding on re-review. The quality bar still applies.

| Report and effort | Rubric matches | Total time | Median time | Visible output tokens | Uncached input tokens | Estimated API cost |
|---|---:|---:|---:|---:|---:|---:|
| Full report, high | 14/14 | 300.96 s | 23.09 s | 7,850 | 87,901 | $0.35259 |
| Final concise report, high | 14/14 | 233.27 s | 15.29 s | 5,135 | 82,637 | $0.31230 |
| Final concise report, medium | 14/14 | 193.97 s | 14.12 s | 4,769 | 84,959 | $0.28931 |

At high effort the final format reduced summed time by 22.5%, visible
output by 34.6% and estimated cost by 11.4% against the full report.
At the same concise format, medium reduced time another 16.8% and cost
another 7.4%. Uncached input increased 2.8% at medium, while reasoning
output decreased from 2,452 to 693 tokens. The concise medium arm retained
the contract-conflict clarification and identified the open blocker in
both runs of the re-review fixture.

| Fixture | Full high mean time / cost | Concise high mean time / cost | Concise medium mean time / cost |
|---|---:|---:|---:|
| Local fix | 23.86 s / $0.02908 | 17.64 s / $0.02651 | 15.14 s / $0.02434 |
| Multi-file change | 23.15 s / $0.02336 | 21.35 s / $0.02893 | 16.04 s / $0.02041 |
| Re-review | 25.05 s / $0.02242 | 13.48 s / $0.01932 | 11.82 s / $0.02291 |
| Incomplete project | 20.80 s / $0.01910 | 21.09 s / $0.02414 | 18.14 s / $0.02434 |
| Clean change | 19.38 s / $0.03005 | 13.76 s / $0.02078 | 9.56 s / $0.01763 |
| Deployment artifact | 22.86 s / $0.02259 | 16.23 s / $0.01744 | 14.76 s / $0.01728 |
| Contract conflict | 15.39 s / $0.02969 | 13.07 s / $0.01903 | 11.52 s / $0.01775 |

The final implementation format was adopted. These measurements predate the
change of Codex Reviewer balanced from high to medium. This dataset contains
synthetic fixtures and one model, with two measurements
per fixture and arm. Per-run metrics and rubric outcomes for the draft
and final experiments are in [report-format-runs.csv](report-format-runs.csv).

## Four external benchmark datasets

The external slice contains 40 pinned cases, ten per benchmark. Each case
ran once per arm on GPT-6.2 Sol with Codex CLI 0.171.0-alpha.13, with the order
rotated within each benchmark. Time and API Standard / Short cost cover the
Reviewer invocation and its tool reads. The grading calls are outside those
measurements. Dataset runners overlapped with up to ten concurrent Reviewer
calls each. See [fixture selection and scoring](../external/README.md).

Scores count matches against selected upstream references. Cross-Review
planted defects, Qodo functional findings, SWE historical review comments and
GitHub validated PR-introduced findings are different reference types.
Cross-Review used full synthetic repositories. The other three datasets
used complete selected patches with available changed files at the recorded
head. Results apply to this slice and its evidence scope.

| Dataset | Reviewer | Cases | Gold matched | Total time | Median | API estimate |
|---|---|---:|---:|---:|---:|---:|
| cross | original | 10 | 9/9 | 1211.03 s | 119.92 s | $2.1258 |
| cross | current-high | 10 | 9/9 | 1040.31 s | 97.93 s | $1.8926 |
| cross | current-medium | 10 | 9/9 | 511.46 s | 51.47 s | $1.2858 |
| qodo | original | 10 | 17/30 | 821.71 s | 89.92 s | $1.2498 |
| qodo | current-high | 10 | 16/30 | 635.36 s | 64.89 s | $1.1167 |
| qodo | current-medium | 10 | 17/30 | 431.50 s | 45.64 s | $0.8063 |
| swe | original | 10 | 1/19 | 928.58 s | 94.81 s | $1.4390 |
| swe | current-high | 10 | 1/19 | 650.22 s | 61.57 s | $1.2543 |
| swe | current-medium | 10 | 1/19 | 385.48 s | 39.64 s | $0.9004 |
| github | original | 10 | 13/29 | 983.00 s | 79.55 s | $1.3618 |
| github | current-high | 10 | 12/29 | 648.62 s | 47.57 s | $0.9726 |
| github | current-medium | 10 | 11/29 | 372.88 s | 34.67 s | $0.8854 |
| all | original | 40 | 40/87 | 3944.32 s | 98.57 s | $6.1765 |
| all | current-high | 40 | 38/87 | 2974.51 s | 70.00 s | $5.2362 |
| all | current-medium | 40 | 38/87 | 1701.32 s | 40.72 s | $3.8779 |

The current high and medium each matched 38 of 87 reference items. The
original matched 40. All three matched all nine Cross-Review planted
defects. On its four clean or decoy controls, the original and current
medium approved zero, and current high approved one. Some returned
findings concern test adequacy outside the planted-defect labels. The
benchmark does not classify those findings as false. SWE-PRBench's
selected references include historical questions and suggestions, and
the matched item for all three arms was the same shallow-copy issue.

One GitHub ReviewBench medium invocation timed out at 360 seconds and
completed on retry in 36.36 seconds. The table includes the successful
retry. Adding the timeout gives 2,061.32 summed seconds across the 41
medium attempts, a 47.7% reduction from the original. Native usage for
the timed-out call was unavailable. Per-run
telemetry, matches, verdicts and attempts are in
[external-review-runs.csv](external-review-runs.csv).
