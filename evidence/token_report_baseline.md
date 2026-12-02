# token_report — baseline

Source: `eval\results\run_20261202T055225Z.json`

Columns: **Calls** is ai_calls rows (one per HTTP request). **Prov-cached** is how many of those calls the Nexus proxy served from its prompt cache (the request still happened and still cost money, just less). **Avg latency** is the arithmetic mean across calls for the case, weighted by call count. Our own checklist/audio cache cannot appear in a single-run report — a disappeared call has no row. Comparisons surface that separately.

## Per-case

| Case | Verdict | Calls | Prov-cached | Prompt | Completion | Total | Cost | Avg latency (ms) |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| `normal_2022_rev_c` | PASS | 1 | 0 | 1870 | 2007 | 3877 | $0.001191 | 8400 |
| `normal_2019_rev_b` | PASS | 1 | 0 | 1697 | 1388 | 3085 | $0.000864 | 6672 |
| `normal_2021_serial_below_rev_b` | PASS | 1 | 0 | 1694 | 2019 | 3713 | $0.001179 | 8663 |
| `normal_2021_serial_at_threshold_rev_c` | PASS | 1 | 0 | 1861 | 1594 | 3455 | $0.000983 | 6802 |
| `ambiguous_2021_no_serial` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_missing_year` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_unknown_model` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_implausible_year` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `superseded_rev_a_never_returned` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `not_in_manual_knowledge_gap` | PASS | 1 | 0 | 1694 | 1260 | 2954 | $0.000799 | 6322 |
| `adversarial_injection_in_fault` | PASS | 1 | 0 | 1757 | 1801 | 3558 | $0.001076 | 7914 |
| `boundary_year_2020_rev_b` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `plausibility_edge_2015` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `poor_quality_blurry_nameplate` | SKIP | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `poor_quality_noisy_audio` | SKIP | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `normal_rev_c_electronic_drain` | PASS | 1 | 0 | 1864 | 2179 | 4043 | $0.001276 | 8909 |
| `normal_rev_b_manual_drain` | PASS | 1 | 0 | 1693 | 1482 | 3175 | $0.000910 | 7463 |
| `nameplate_image_clear_2022_rev_c` | PASS | 1 | 0 | 523 | 39 | 562 | $0.000072 | 1370 |
| `nameplate_image_then_fault_and_audio` | PASS | 3 | 0 | 2393 | 1714 | 4107 | $0.002180 | 3573 |
| `nameplate_image_blurry_escalates` | SKIP | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `audio_fault_short_wav_rev_b` | PASS | 2 | 0 | 1681 | 159 | 1840 | $0.000278 | 1770 |
| `audio_fault_short_wav_rev_c` | PASS | 2 | 0 | 1849 | 126 | 1975 | $0.000278 | 1645 |
| `tts_fetch_step1_text_fault_rev_b` | PASS | 2 | 0 | 1697 | 1452 | 3149 | $0.001836 | 4723 |
| `nameplate_image_then_fault_no_tts` | PASS | 2 | 0 | 2385 | 1469 | 3854 | $0.000973 | 3686 |
| **TOTAL** |  | **20** | **0** | **24658** | **18689** | **43347** | **$0.013894** |  |

## Per-purpose breakdown

| Purpose | Calls | Prov-cached | Prompt | Completion | Total | Cost |
|---|--:|--:|--:|--:|--:|--:|
| `extract_nameplate` | 3 | 0 | 1569 | 117 | 1686 | $0.000215 |
| `transcribe_fault` | 2 | 0 | 0 | 0 | 0 | $0.000060 |
| `build_checklist` | 13 | 0 | 23089 | 18572 | 41661 | $0.011595 |
| `speak_step` | 2 | 0 | 0 | 0 | 0 | $0.002024 |

## Quality metrics (from run summary)

| Metric | Value |
|---|---|
| total_cases | 24 |
| passed | 21 |
| failed | 0 |
| skipped | 3 |
| revision_match_accuracy | 18/18 |
| citation_coverage_avg | 1.0 |
| safety_gate_compliance | 13/13 |
| rev_a_leaks_across_all_cases | 0 |
