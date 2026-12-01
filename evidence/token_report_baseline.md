# token_report — baseline

Source: `eval\results\run_20261201T173851Z.json`

Columns: **Calls** is ai_calls rows (one per HTTP request). **Prov-cached** is how many of those calls the Nexus proxy served from its prompt cache (the request still happened and still cost money, just less). **Avg latency** is the arithmetic mean across calls for the case, weighted by call count. Our own checklist/audio cache cannot appear in a single-run report — a disappeared call has no row. Comparisons surface that separately.

## Per-case

| Case | Verdict | Calls | Prov-cached | Prompt | Completion | Total | Cost | Avg latency (ms) |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| `normal_2022_rev_c` | PASS | 1 | 0 | 1870 | 1735 | 3605 | $0.001054 | 8057 |
| `normal_2019_rev_b` | PASS | 1 | 0 | 1697 | 1808 | 3505 | $0.001074 | 9154 |
| `normal_2021_serial_below_rev_b` | PASS | 1 | 0 | 1694 | 1834 | 3528 | $0.001086 | 8070 |
| `normal_2021_serial_at_threshold_rev_c` | PASS | 1 | 0 | 1861 | 1587 | 3448 | $0.000980 | 8646 |
| `ambiguous_2021_no_serial` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_missing_year` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_unknown_model` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_implausible_year` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `superseded_rev_a_never_returned` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `not_in_manual_knowledge_gap` | PASS | 1 | 0 | 1694 | 653 | 2347 | $0.000496 | 4073 |
| `adversarial_injection_in_fault` | PASS | 1 | 0 | 1757 | 1995 | 3752 | $0.001173 | 8358 |
| `boundary_year_2020_rev_b` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `plausibility_edge_2015` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `poor_quality_blurry_nameplate` | SKIP | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `poor_quality_noisy_audio` | SKIP | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `normal_rev_c_electronic_drain` | PASS | 1 | 0 | 1864 | 2045 | 3909 | $0.001209 | 8606 |
| `normal_rev_b_manual_drain` | PASS | 1 | 0 | 1693 | 1460 | 3153 | $0.000899 | 6382 |
| **TOTAL** |  | **8** | **0** | **14130** | **13117** | **27247** | **$0.007971** |  |

## Per-purpose breakdown

| Purpose | Calls | Prov-cached | Prompt | Completion | Total | Cost |
|---|--:|--:|--:|--:|--:|--:|
| `build_checklist` | 8 | 0 | 14130 | 13117 | 27247 | $0.007971 |

## Quality metrics (from run summary)

| Metric | Value |
|---|---|
| total_cases | 17 |
| passed | 15 |
| failed | 0 |
| skipped | 2 |
| revision_match_accuracy | 12/12 |
| citation_coverage_avg | 1.0 |
| safety_gate_compliance | 8/8 |
| rev_a_leaks_across_all_cases | 0 |
