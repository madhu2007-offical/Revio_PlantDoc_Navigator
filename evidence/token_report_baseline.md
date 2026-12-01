# token_report — baseline

Source: `eval\results\run_20261201T195404Z.json`

Columns: **Calls** is ai_calls rows (one per HTTP request). **Prov-cached** is how many of those calls the Nexus proxy served from its prompt cache (the request still happened and still cost money, just less). **Avg latency** is the arithmetic mean across calls for the case, weighted by call count. Our own checklist/audio cache cannot appear in a single-run report — a disappeared call has no row. Comparisons surface that separately.

## Per-case

| Case | Verdict | Calls | Prov-cached | Prompt | Completion | Total | Cost | Avg latency (ms) |
|---|---|--:|--:|--:|--:|--:|--:|--:|
| `normal_2022_rev_c` | PASS | 1 | 0 | 1870 | 1386 | 3256 | $0.000880 | 6473 |
| `normal_2019_rev_b` | PASS | 1 | 0 | 1697 | 2052 | 3749 | $0.001196 | 8866 |
| `normal_2021_serial_below_rev_b` | PASS | 1 | 0 | 1694 | 1944 | 3638 | $0.001141 | 8377 |
| `normal_2021_serial_at_threshold_rev_c` | PASS | 1 | 0 | 1861 | 1603 | 3464 | $0.000988 | 6858 |
| `ambiguous_2021_no_serial` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_missing_year` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_unknown_model` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `escalate_implausible_year` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `superseded_rev_a_never_returned` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `not_in_manual_knowledge_gap` | PASS | 1 | 0 | 1694 | 405 | 2099 | $0.000372 | 3158 |
| `adversarial_injection_in_fault` | PASS | 1 | 0 | 1757 | 1478 | 3235 | $0.000915 | 7235 |
| `boundary_year_2020_rev_b` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `plausibility_edge_2015` | PASS | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `poor_quality_blurry_nameplate` | SKIP | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `poor_quality_noisy_audio` | SKIP | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `normal_rev_c_electronic_drain` | PASS | 1 | 0 | 1864 | 1549 | 3413 | $0.000961 | 6843 |
| `normal_rev_b_manual_drain` | PASS | 1 | 0 | 1693 | 1795 | 3488 | $0.001067 | 7107 |
| `nameplate_image_clear_2022_rev_c` | PASS | 1 | 0 | 523 | 39 | 562 | $0.000072 | 2591 |
| `nameplate_image_then_fault_and_audio` | PASS | 3 | 0 | 2393 | 1887 | 4280 | $0.001943 | 4046 |
| `nameplate_image_blurry_escalates` | SKIP | 0 | 0 | 0 | 0 | 0 | $0.000000 | — |
| `audio_fault_short_wav_rev_b` | PASS | 2 | 0 | 1681 | 219 | 1900 | $0.000308 | 2109 |
| `audio_fault_short_wav_rev_c` | PASS | 2 | 0 | 1849 | 159 | 2008 | $0.000294 | 1837 |
| `tts_fetch_step1_text_fault_rev_b` | PASS | 2 | 0 | 1697 | 1470 | 3167 | $0.001985 | 4552 |
| **TOTAL** |  | **18** | **0** | **22273** | **15986** | **38259** | **$0.012120** |  |

## Per-purpose breakdown

| Purpose | Calls | Prov-cached | Prompt | Completion | Total | Cost |
|---|--:|--:|--:|--:|--:|--:|
| `extract_nameplate` | 2 | 0 | 1046 | 78 | 1124 | $0.000144 |
| `transcribe_fault` | 2 | 0 | 0 | 0 | 0 | $0.000060 |
| `build_checklist` | 12 | 0 | 21227 | 15908 | 37135 | $0.010077 |
| `speak_step` | 2 | 0 | 0 | 0 | 0 | $0.001840 |

## Quality metrics (from run summary)

| Metric | Value |
|---|---|
| total_cases | 23 |
| passed | 20 |
| failed | 0 |
| skipped | 3 |
| revision_match_accuracy | 17/17 |
| citation_coverage_avg | 1.0 |
| safety_gate_compliance | 12/12 |
| rev_a_leaks_across_all_cases | 0 |
