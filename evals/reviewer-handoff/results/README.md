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
