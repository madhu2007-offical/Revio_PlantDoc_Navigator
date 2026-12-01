# token_report — zero_change (baseline vs optimized)

- Baseline:  `eval\results\run_20261201T173851Z.json`
- Optimized: `eval\results\run_20261201T173851Z.json`

Two kinds of cache are distinguished:

- **★ own-cache** — a call that disappeared entirely between runs. The ai_calls table has NO row for that case/purpose in the optimised run because the backend served the answer from its own checklist/audio cache; no HTTP request left the box.
- **prov-cached** — a call that still happened but was served from the Nexus proxy's prompt cache (ai_calls row present with `cached = 1`). The request happened and cost money, just less.

## Per-case

| Case | Baseline calls / cost | Optimized calls / cost | Δcalls | Δtotal tokens | Δcost | Note |
|---|--:|--:|--:|--:|--:|---|
| `adversarial_injection_in_fault` | 1 / $0.001173 | 1 / $0.001173 | +0 (+0.0%) | +0 (+0.0%) | +0 (+0.0%) |  |
| `ambiguous_2021_no_serial` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `boundary_year_2020_rev_b` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `escalate_implausible_year` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `escalate_missing_year` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `escalate_unknown_model` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `normal_2019_rev_b` | 1 / $0.001074 | 1 / $0.001074 | +0 (+0.0%) | +0 (+0.0%) | +0 (+0.0%) |  |
| `normal_2021_serial_at_threshold_rev_c` | 1 / $0.000980 | 1 / $0.000980 | +0 (+0.0%) | +0 (+0.0%) | +0 (+0.0%) |  |
| `normal_2021_serial_below_rev_b` | 1 / $0.001086 | 1 / $0.001086 | +0 (+0.0%) | +0 (+0.0%) | +0 (+0.0%) |  |
| `normal_2022_rev_c` | 1 / $0.001054 | 1 / $0.001054 | +0 (+0.0%) | +0 (+0.0%) | +0 (+0.0%) |  |
| `normal_rev_b_manual_drain` | 1 / $0.000899 | 1 / $0.000899 | +0 (+0.0%) | +0 (+0.0%) | +0 (+0.0%) |  |
| `normal_rev_c_electronic_drain` | 1 / $0.001209 | 1 / $0.001209 | +0 (+0.0%) | +0 (+0.0%) | +0 (+0.0%) |  |
| `not_in_manual_knowledge_gap` | 1 / $0.000496 | 1 / $0.000496 | +0 (+0.0%) | +0 (+0.0%) | +0 (+0.0%) |  |
| `plausibility_edge_2015` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `poor_quality_blurry_nameplate` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `poor_quality_noisy_audio` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |
| `superseded_rev_a_never_returned` | 0 / $0.000000 | 0 / $0.000000 | 0 (—) | 0 (—) | 0 (—) |  |

## Totals

| Metric | Baseline | Optimized | Δ absolute | Δ % |
|---|--:|--:|--:|--:|
| calls | 8 | 8 | +0 | +0.0% |
| prompt tokens | 14130 | 14130 | +0 | +0.0% |
| completion tokens | 13117 | 13117 | +0 | +0.0% |
| total tokens | 27247 | 27247 | +0 | +0.0% |
| provider-cached calls | 0 | 0 | 0 | — |
| cost (USD) | $0.007971 | $0.007971 | +0 | +0.0% |

## Quality metrics side-by-side

| Metric | Baseline | Optimized |
|---|---|---|
| revision_match_accuracy | 12/12 | 12/12 |
| citation_coverage_avg | 1.0 | 1.0 |
| safety_gate_compliance | 8/8 | 8/8 |
| rev_a_leaks_across_all_cases | 0 | 0 |
| passed | 15 | 15 |
| failed | 0 | 0 |
| skipped | 2 | 2 |
