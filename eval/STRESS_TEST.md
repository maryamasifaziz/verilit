# Stress test (planned before running)

Written on 2026-11-28, before any stress-test claim was generated or labeled.

## Why

On the main test set (25 questions, `eval/runs/`) the Claim Generator is told to write only
claims stated in an abstract, and 185 of its 190 claims were Supported. With 5 unsupported
claims there is almost nothing for verification to catch, so that test cannot show whether
verification helps. This test makes the generator less careful, as a typical research
assistant prompt would, so that the baseline makes more errors, and measures how many of
them each verification setup removes.

## Design

- **Questions:** 10 of the 25 test questions, drawn once with a fixed seed (2026) and
  stratified by area: 3 NLP, 3 ML, 2 Cybersecurity, 2 AI. `scripts/run_stress_test.py` does
  the draw.
- **Generator:** the `loose` prompt in `verilit/agents.py` (`LOOSE_CLAIM_PROMPT`): informative
  claims that may draw on the model's own knowledge. Everything else (LLM, planner, retrieval,
  2 claims per sub-question) is as in the main test.
- **Systems, all on the same generated claims:**
  1. **Baseline:** no verification; presents every claim.
  2. **VeriLit v1:** the first version (full-abstract NLI scoring, no detail check, the
     original feedback loop), replayed on these claims.
  3. **VeriLit v2:** best-passage NLI scoring, the LLM detail check, and a loop that moves a
     claim to a new paper only if it passes every check there. These changes were chosen on
     SciFact val (`results/detail_check_val.json`) after the main-test error analysis.
- **Labels:** every original claim and every final claim either VeriLit version presents
  that was not labeled already. Both annotators label every row, blind to the system
  and the Verifier's verdict, following `eval/LABELING.md`. Disagreements are settled by
  discussion; Cohen's kappa is reported from the labels as first given.
- **Metrics:** the same as the main test (`scripts/score_eval.py`): unsupported-claim rate,
  contradicted rate, citation correctness, evidence coverage, feedback-loop success, and
  the Verifier's precision and recall against the labels.
- **Reporting:** all three systems are reported, whatever the result. No setting is
  changed after the labels are in.
