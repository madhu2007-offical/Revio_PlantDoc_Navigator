# token_report — v1_optimized (baseline vs optimized)

- Baseline:  `eval\results\run_20261202T060232Z.json`
- Optimized: `eval\results\run_20261203T075231Z.json`

Two kinds of cache are distinguished:

- **★ own-cache** — a call that disappeared entirely between runs. The ai_calls table has NO row for that case/purpose in the optimised run because the backend served the answer from its own checklist/audio cache; no HTTP request left the box.
- **prov-cached** — a call that still happened but was served from the Nexus proxy's prompt cache (ai_calls row present with `cached = 1`). The request happened and cost money, just less.

## Per-case

| Case | Baseline calls / cost | Optimized calls / cost | Δcalls | Δtotal tokens | Δcost | Note |
|---|--:|--:|--:|--:|--:|---|
| `adversarial_injection_in_fault` | 1 / $0.000880 | 2 / $0.000065 | +1 (+100.0%) | -1356 (-42.8%) | -0.000815 (-92.6%) |  |
| `ambiguous_2021_no_serial` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `audio_fault_short_wav_rev_b` | 2 / $0.000274 | 1 / $0.000000 | -1 (-50.0%) | -1833 (-100.0%) | -0.000274 (-100.0%) |  |
| `audio_fault_short_wav_rev_c` | 2 / $0.000312 | 1 / $0.000000 | -1 (-50.0%) | -2043 (-100.0%) | -0.000312 (-100.0%) |  |
| `boundary_year_2020_rev_b` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `escalate_implausible_year` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `escalate_missing_year` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `escalate_unknown_model` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `nameplate_image_blurry_escalates` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `nameplate_image_clear_2022_rev_c` | 1 / $0.000072 | 1 / $0.000000 | +0 (+0.0%) | -562 (-100.0%) | -0.000072 (-100.0%) |  |
| `nameplate_image_then_fault_and_audio` | 3 / $0.001763 | 1 / $0.000000 | -2 (-66.7%) | -4289 (-100.0%) | -0.001763 (-100.0%) |  |
| `nameplate_image_then_fault_no_tts` | 1 / $0.000000 | 1 / $0.000000 | +0 (+0.0%) | 0 (—) | 0 (—) |  |
| `normal_2019_rev_b` | 1 / $0.001082 | 1 / $0.000063 | +0 (+0.0%) | -2424 (-68.8%) | -0.001020 (-94.2%) |  |
| `normal_2021_serial_at_threshold_rev_c` | 1 / $0.001153 | 1 / $0.000060 | +0 (+0.0%) | -2633 (-69.4%) | -0.001093 (-94.8%) |  |
| `normal_2021_serial_below_rev_b` | 1 / $0.001187 | 1 / $0.000058 | +0 (+0.0%) | -2665 (-71.5%) | -0.001129 (-95.1%) |  |
| `normal_2022_rev_c` | 1 / $0.001036 | 1 / $0.000053 | +0 (+0.0%) | -2451 (-68.7%) | -0.000983 (-94.9%) |  |
| `normal_rev_b_manual_drain` | 1 / $0.001300 | 1 / $0.000062 | +0 (+0.0%) | -2864 (-72.4%) | -0.001238 (-95.2%) |  |
| `normal_rev_c_electronic_drain` | 1 / $0.001264 | 1 / $0.000064 | +0 (+0.0%) | -2825 (-70.3%) | -0.001200 (-94.9%) |  |
| `not_in_manual_knowledge_gap` | 1 / $0.000461 | 1 / $0.000042 | +0 (+0.0%) | -1094 (-48.0%) | -0.000419 (-90.8%) |  |
| `plausibility_edge_2015` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `poor_quality_blurry_nameplate` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `poor_quality_noisy_audio` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `repeat_electronic_drain_rev_c` | 1 / $0.001250 | 0 / $0.000000 | -1 (-100.0%) | -3996 (-100.0%) | -0.001250 (-100.0%) | ★ own-cache |
| `repeat_manual_drain_rev_b` | 1 / $0.001031 | 0 / $0.000000 | -1 (-100.0%) | -3417 (-100.0%) | -0.001031 (-100.0%) | ★ own-cache |
| `repeat_oil_leak_rev_b` | 1 / $0.000848 | 0 / $0.000000 | -1 (-100.0%) | -3054 (-100.0%) | -0.000848 (-100.0%) | ★ own-cache |
| `superseded_rev_a_never_returned` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `tts_fetch_step1_text_fault_rev_b` | 2 / $0.001785 | 1 / $0.000196 | -1 (-50.0%) | -3527 (-100.0%) | -0.001589 (-89.0%) |  |

## Totals

| Metric | Baseline | Optimized | Δ absolute | Δ % |
|---|--:|--:|--:|--:|
| calls | 22 | 15 | -7 | -31.8% |
| prompt tokens | 27533 | 8516 | -19017 | -69.1% |
| completion tokens | 23219 | 1203 | -22016 | -94.8% |
| total tokens | 50752 | 9719 | -41033 | -80.9% |
| provider-cached calls | 0 | 0 | 0 | — |
| cost (USD) | $0.015699 | $0.000662 | -0.015036 | -95.8% |

## Quality metrics side-by-side

| Metric | Baseline | Optimized |
|---|---|---|
| revision_match_accuracy | 20/21 | 18/21 |
| citation_coverage_avg | 1.0 | 1.0 |
| safety_gate_compliance | 15/15 | 12/12 |
| rev_a_leaks_across_all_cases | 0 | 0 |
| passed | 23 | 18 |
| failed | 1 | 6 |
| skipped | 3 | 3 |
