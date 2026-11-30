# VeriLit: Self-Verifying Multi-Agent Research Assistant

Project report · Maryam Asif (23k-0505), Nimra Ashraf (23k-0867) · Nov 30, 2026

## Abstract

LLM research assistants often state claims their cited papers do not support. VeriLit is a five-agent research assistant that checks every generated claim against the abstract of the paper it cites before the claim reaches the literature review. A Planner splits the question into sub-questions, a Retriever finds papers on Semantic Scholar and arXiv, a Claim Generator writes atomic claims with one citation each, a Verifier labels each claim Supported, Contradicted or Insufficient Evidence with a calibrated confidence, and a Synthesizer writes the review from verified claims only. Unsupported claims go through a feedback loop of re-retrieval or revision, up to two retries.

The Verifier is a DeBERTa-v3-small NLI model fine-tuned on SciFact. On the SciFact dev split it raises macro-F1 from 0.431 (off the shelf) to 0.738, and temperature scaling lowers its expected calibration error from 0.161 to 0.062. For retrieval, semantic search finds 86.6% of gold evidence abstracts in the top 5, against 82.8% for BM25. The full system is compared with a no-verification baseline on 25 research questions across AI, ML, NLP and cybersecurity, with 195 claims labeled by two annotators (Cohen's kappa 1.0 on 30 shared items). The generated claims were already faithful (97.4% supported), and the first version of VeriLit did not reduce unsupported claims (4.3% against the baseline's 2.6%): the Verifier accepted all 5 unsupported claims, and its false rejections sent supported claims into a feedback loop that moved some of them to the wrong paper. A second version, with its changes chosen on SciFact, accepts on the best 3-sentence passage, adds an LLM detail check and moves a claim to a new paper only if it passes every check there. In a stress test planned in advance, with a less careful claim generator, the baseline presents 33.8% unsupported claims and VeriLit v2 20.3%, fixing 10 of the baseline's errors and introducing none (p = 0.002).

## 1. Introduction

A literature review is only as reliable as its citations. LLM-based research assistants can retrieve and summarize papers quickly, but they also produce fluent claims that the cited paper does not state: a wrong number, an overgeneralized result, or a finding attributed to the wrong study. A reader cannot tell these apart from correct claims without opening every source.

VeriLit adds a verification stage between generation and the final review. Each factual claim is a single checkable statement that cites exactly one paper, and a fine-tuned natural language inference (NLI) model checks it against that paper's abstract. Claims that fail are re-retrieved or revised; claims that still fail are shown as unverified and kept out of the review. VeriLit tests whether a claim faithfully reflects its source, not whether the published paper itself is correct.

Our contributions:

- A five-agent pipeline (Planner, Retriever, Claim Generator, Verifier, Synthesizer) with a verification feedback loop, running entirely on free-tier services.
- A Verifier fine-tuned on SciFact with calibrated confidence scores, which decide when a claim is accepted, retried or marked unverified.
- An evaluation of the Verifier and the retriever on SciFact, and of the full system against a no-verification baseline on a hand-labeled test set of 25 research questions.
- A public, reproducible implementation: [github.com/maryamasifaziz/verilit](https://github.com/maryamasifaziz/verilit).

## 2. Related work

**Retrieval-augmented generation.** RAG grounds a language model's output in retrieved documents [1]. It reduces but does not remove unsupported statements: the model can still misread, merge or overstate what it retrieved. Work on generating text with citations measures exactly this gap between a statement and the source it cites [2].

**Scientific claim verification.** FEVER framed fact verification as labeling a claim Supported, Refuted or Not Enough Info against retrieved evidence [3]. SciFact applied the same framing to scientific claims checked against paper abstracts [4]; VeriLit uses SciFact to train and evaluate its Verifier.

**Hallucination detection and factuality.** SelfCheckGPT detects hallucinations from inconsistency across sampled outputs [5], and FActScore scores long-form text by splitting it into atomic facts and checking each against a knowledge source [6]. VeriLit follows the atomic-claim idea but checks each claim against the one paper it cites, so a failure points to a specific claim and source.

**Models and calibration.** The Verifier fine-tunes a DeBERTa-v3 NLI model [7], calibrates it with temperature scaling [8], and the retriever ranks papers with BGE embeddings [9].

## 3. System design

VeriLit runs five agents in order, with a feedback loop between the Verifier and the Retriever and Claim Generator (Figure 1).

![Figure 1: VeriLit workflow, 5 agents and a retry loop of at most 2](figures/fig1-workflow.png)

*Figure 1 · VeriLit workflow: 5 agents, a retry loop of at most 2.* A claim reaches the review only if the Verifier accepts it; otherwise it is re-retrieved or revised and checked again, and after two failed retries it is listed as unverified.

- **Planner** (LLM). Splits the question into 3 to 4 sub-questions, for example methods, reported results, benchmarks and limitations, each with a short keyword search query.
- **Retriever.** Searches Semantic Scholar (20 results) and arXiv (10 results) with the query, removes duplicates and papers without an abstract, and ranks the rest against the sub-question by cosine similarity of BGE embeddings (bge-small-en-v1.5). The top 5 papers go to the Claim Generator.
- **Claim Generator** (LLM). Writes up to 3 claims per sub-question (2 in the evaluation). Each claim is one self-contained, checkable statement that cites exactly one of the retrieved papers and is stated in its abstract.
- **Verifier.** The fine-tuned NLI model (Section 5) scores the claim (hypothesis) against the cited paper's title and abstract (premise). A claim is accepted when its calibrated probability of Supported is at least 0.7. In VeriLit v2 the score is taken on the best 3-sentence passage, and an accepted claim must also pass a detail check: the LLM confirms that every number, name and condition in the claim is in the abstract (Section 5).
- **Synthesizer** (LLM). Writes a 250 to 400 word review from the accepted claims only and names the sub-questions left without evidence.

**Feedback loop.** A claim that is not accepted is retried up to 2 times. If the cited abstract gives insufficient evidence, the Retriever searches with the claim itself and the Verifier checks it against the top 3 new papers; in v1 VeriLit switches to a new paper if it scores higher; in v2 only if the claim passes every check there. Otherwise, or if re-retrieval did not help, the Claim Generator rewrites the claim to state only what the abstract says (in v2 it is told which detail the detail check found unstated). A claim still not accepted after the limit is listed as unverified and left out of the review.

**Design choices.**

- Reference numbers are assigned by code, not by the LLM, and the report flags any citation in the review that has no matching reference. The LLM therefore cannot invent a citation.
- Claims are checked against abstracts, because both search APIs return abstracts and SciFact evidence is abstract-level, so the Verifier sees the same kind of text in training and in use.
- All services are free tier. The LLM is Gemini 3.5 Flash-Lite through its OpenAI-compatible API (a Groq preset is the fallback). Requests are spaced to stay under per-minute limits, retried with exponential backoff, and every LLM reply and search result is cached on disk, so a re-run costs no quota and is reproducible. One question takes about 5 to 8 LLM requests and 30 to 120 seconds.
- A no-verification baseline runs the same Planner, Retriever and Claim Generator and synthesizes from all claims, so the two systems differ only in the verification stage.

## 4. Data

**SciFact.** SciFact [4] pairs scientific claims with the abstracts they cite: 809 training claims, 300 dev claims and 300 test claims, over a corpus of 5,183 abstracts. Test labels are not public, so the dev split serves as our final test set. We turn each (claim, cited abstract) into one pair, with the premise being the paper's title plus full abstract:

- SUPPORT rationales → **Supported** (NLI entailment)
- CONTRADICT rationales → **Contradicted** (contradiction)
- cited but no rationale → **Insufficient Evidence** (neutral)

We hold out 15% of the training claims as a validation set, split by claim so that no claim appears in both, and keep dev untouched until final results.

| Split | Claims | Pairs | Supported | Contradicted | Insufficient |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train | 688 | 780 | 323 | 167 | 290 |
| Validation | 121 | 139 | 47 | 27 | 65 |
| Dev (test) | 300 | 340 | 138 | 71 | 131 |

SciFact is biomedical. It validates the Verifier's claim checking but not its transfer to AI, ML, NLP and cybersecurity papers; the custom test set covers that gap.

**Custom test set.** 25 research questions: 9 in NLP, 6 in ML, 6 in cybersecurity and 4 in general AI (Appendix A). VeriLit runs on each with 2 claims per sub-question. Every original claim is labeled by hand, and these are also the baseline's claims; claims the feedback loop changed and then verified are labeled again in their final form. Each row of the labeling sheet shows a claim and its cited abstract, shuffled across questions and without the Verifier's verdict. The two authors label separately, with 30 rows shared to measure agreement, following a written guide (Appendix B).

**Literature sources.** Semantic Scholar and arXiv are search sources at run time, not training data.

## 5. Verifier training and evaluation

Fine-tuning raises the Verifier's macro-F1 on SciFact dev from 0.431 to 0.738, and calibration cuts its expected calibration error (ECE) from 0.161 to 0.062 without changing any prediction.

| Verifier (SciFact dev, 340 pairs) | Accuracy | Macro-F1 | ECE |
| --- | ---: | ---: | ---: |
| Off-the-shelf NLI (baseline) | 0.482 | 0.431 | 0.458 |
| Fine-tuned | 0.756 | 0.738 | 0.161 |
| Fine-tuned + calibrated (T = 1.908) | 0.756 | 0.738 | **0.062** |
| Fine-tuned + calibrated, best passage (T = 2.223) | 0.741 | 0.728 | 0.086 |

**Baseline.** The off-the-shelf model is cross-encoder/nli-deberta-v3-small, trained on general NLI data. Given a full abstract as premise, it labels most claims Insufficient: it calls 113 of the 138 Supported pairs Insufficient, so Supported recall is 0.130.

**Fine-tuning.** We fine-tune the same model on the 780 training pairs, keeping its pretrained 3-way head (entailment, contradiction and neutral map directly to our three labels). Settings: AdamW, learning rate 2e-5, weight decay 0.01, effective batch 16, 5 epochs with 10% linear warmup, maximum length 512 tokens (the abstract is truncated, never the claim), seed 42. After each epoch we score the validation set and keep the epoch with the best macro-F1, which was epoch 5 (validation macro-F1 0.791). Training took about 11 minutes per epoch on a 4-core CPU.

![Figure 2: validation macro-F1 and calibration error over the 5 training epochs](figures/fig2-training.png)

*Figure 2 · results/finetuned_dev/training_log.json and results/calibration_val.json, first training run.* The model keeps getting more confident after its accuracy stops improving, which is why the calibration step follows training.

**Calibration.** We fit a single temperature T on the validation set by minimizing negative log-likelihood (temperature scaling [8]). T = 1.908 means the fine-tuned model was over-confident; dividing its logits by T lowers validation ECE from 0.148 to 0.099 and dev ECE from 0.161 to 0.062. The calibrated probability of Supported is VeriLit's confidence score. We accept a claim at P(Supported) ≥ 0.7: on validation, 84% of the pairs accepted at that threshold are truly Supported, and 57% of Supported pairs are accepted. Failed claims are retried, so we favour precision over recall.

**Full abstract or best passage.** On a long abstract the evidence for a claim can be one sentence among many. We tested an alternative that scores the claim against every window of 3 consecutive sentences (plus the full abstract) and keeps the window with the lowest Insufficient probability. We chose between the two on validation before looking at dev: macro-F1 0.791 for the full abstract against 0.781 for passages, so the full abstract is the default, and dev agrees (table above). Passages find more Supported claims (recall 0.812 against 0.768 on dev) but also accept more that are not. VeriLit records both scores for every claim, so Section 7 compares them on AI-domain papers too.

**Accept decision and the detail check (VeriLit v2).** VeriLit uses the Verifier for a yes/no decision, accepting at P(Supported) ≥ 0.7, but the evidence mode above was chosen on 3-label macro-F1. Chosen on the accept decision itself, best-passage scoring is better on validation (F1 0.747 against 0.684) and on dev (0.782 against 0.733). The second change is a detail check: Gemini 3.5 Flash-Lite sees each NLI-accepted claim with its abstract and says whether every number, name, condition and scope in the claim is stated there (the prompt is `DETAIL_PROMPT` in `verilit/agents.py`; 6 claims per request). Both changes were made after the error analysis in Section 7 and chosen on SciFact validation, without the test labels:

| Accept decision (SciFact) | Val precision | Val recall | Dev precision | Dev recall | Dev false accepts |
| --- | ---: | ---: | ---: | ---: | ---: |
| NLI, full abstract (v1) | 0.844 | 0.574 | 0.863 | 0.638 | 14 |
| NLI, best passage | 0.773 | 0.723 | 0.829 | 0.739 | 21 |
| Detail check alone | 0.795 | 0.660 | 0.911 | 0.812 | 11 |
| NLI best passage, then detail check (v2) | 0.926 | 0.532 | 0.944 | 0.609 | 5 |

v2 trades recall for precision, which suits VeriLit: a falsely rejected claim is retried, while a falsely accepted one reaches the review. On dev, the detail check alone has the highest F1 (0.858 against 0.782 for the best NLI setting), so an LLM judge is a strong baseline for the fine-tuned Verifier; on validation the order is reversed (0.721 against 0.747). Results are in `results/detail_check_val.json` and `results/detail_check_dev.json`.

**Reproducibility.** A second training run with the same code on a Colab T4 GPU (about 50 seconds per epoch) reached dev accuracy 0.744, macro-F1 0.721 and calibrated ECE 0.067 (T = 1.983), again with epoch 5 best. Two runs therefore differ by about 0.02 macro-F1. All other results in this report use the first run's model.

## 6. Retrieval evaluation

Semantic search finds more of the gold evidence than keyword search at every cutoff: 86.6% of gold abstracts in the top 5, against 82.8% for BM25.

We search all 5,183 SciFact abstracts with each dev claim that has evidence (188 claims, 209 gold abstracts) as the query. Recall@k is the share of gold evidence abstracts that appear in the top k, that is, whether the retrieved text contains the evidence needed to verify the claim. The semantic ranker embeds title plus abstract with bge-small-en-v1.5 [9] and ranks by cosine similarity; the baseline is Okapi BM25 over lowercased words without stop words.

![Figure 3: Recall@k for semantic search and BM25 at k = 1, 3, 5, 10, 20](figures/fig3-retrieval.png)

*Figure 3 · results/retrieval_dev.json, 188 SciFact dev claims with evidence.*

This is a harder test than VeriLit's real use: in the pipeline the ranker chooses 5 papers from a few dozen candidates that the search APIs already matched to the query. Embedding the 5,183 abstracts took about 6 minutes on CPU; BM25 took 3 seconds.

**Hybrid search.** We also combined the two rankings with reciprocal rank fusion (each abstract scores the sum of 1/(60 + rank) over both rankings; Cormack et al., SIGIR 2009). Hybrid search is best at the pipeline's cutoff of 5 (Recall@5 0.880 against 0.866 for semantic and 0.828 for BM25) but worse at 1 (0.670 against 0.699) and about equal at 10 and 20. Because this split is also our test set, semantic search stays the default and hybrid is an option (`--retriever hybrid`).

## 7. Full-system evaluation

**Setup.** VeriLit and the no-verification baseline share the same LLM, papers and generated claims; the baseline presents every original claim, while VeriLit presents only the claims it verified, in their final form. Each of the 25 questions produced 6 to 8 claims (190 in total). Two annotators labeled each claim against the abstract of its cited paper (Supported, Contradicted or Insufficient), plus the final form of the 5 claims the feedback loop changed, so 195 items; 30 items were labeled by both. Results are in `results/custom_eval.json`.

| Metric | Definition | VeriLit | Baseline |
| --- | --- | ---: | ---: |
| Claims presented | | 186 | 190 |
| Unsupported-claim rate | Share of presented claims labeled Contradicted or Insufficient | 4.3% (8) | 2.6% (5) |
| Contradicted rate | Share of presented claims labeled Contradicted | 0.5% (1) | 0.5% (1) |
| Citation correctness | Share of citations whose paper supports the claim (each claim cites one paper, so 1 − unsupported rate) | 95.7% | 97.4% |
| Evidence coverage | Share of the 96 sub-questions with at least one presented claim labeled Supported, so dropping claims cannot score well | 99.0% | 100% |

**The main result is negative.** The generated claims were already faithful: 185 of the 190 original claims (97.4%) are Supported by their cited abstract. Verification did not lower the unsupported-claim rate; VeriLit presented 8 unsupported claims against the baseline's 5. The counts are small (a difference of 3 claims), so the honest reading is that verification made no measurable improvement on this test set, rather than that it made things worse. The reasons are in the two tables below.

**The Verifier on AI-domain papers.** Agreement with the hand labels on the 190 original claims (threshold 0.7):

| Evidence | Precision (accepted → labeled Supported) | Recall (labeled Supported → accepted) | F1 | Unsupported claims caught |
| --- | ---: | ---: | ---: | ---: |
| Full abstract (used) | 0.972 | 0.951 | 0.962 | 0 of 5 |
| Best passage | 0.973 | 0.984 | 0.978 | 0 of 5 |

The Verifier made two kinds of error:

- **It missed every unsupported claim.** All 5 were accepted with P(Supported) between 0.88 and 0.95. They are subtle: each claim is close to its abstract and differs in one detail, such as dropping a condition ("when the conditional probability is Gaussian"), attributing a result to the wrong variant, naming a dataset the abstract does not name, or (the one Contradicted claim) calling a taxonomy of ante-hoc methods post-hoc. A sentence-pair NLI model trained on SciFact does not separate these from paraphrases.
- **It rejected 9 Supported claims.** All 9 claims that entered the feedback loop were already supported by their first paper. Most were stated in long abstracts; one claim describing the SAFE factuality evaluator, taken almost word for word from its paper's abstract, scored 0.10. Passage scoring would have accepted 7 of these 9 (Section 5 found the same trade-off on SciFact).

**Feedback loop.** 9 claims were retried (0.6 retries per question). 5 ended verified (55.6%), but the hand labels confirm only 2 of those 5 (40%):

- **Revision worked twice.** For example, "Another study evaluates image classification performance using four benchmark datasets: MNIST, FashionMNIST, CIFAR10, and CIFAR100" scored 0.56; the revised claim names the method ("The SNNL-augmented Mixture-of-Experts approach is evaluated across four benchmark image classification datasets…") and scored 0.93, and both annotators agree it is Supported.
- **Re-retrieval moved 3 claims to worse papers.** Each claim kept its text but was re-cited to a new paper that the Verifier scored highly (0.86 to 0.96) and the annotators did not. For example, "Chain-of-thought prompting … encourages a large language model to think step by step to improve performance on reasoning tasks" was moved from a paper on chain-of-thought prompting (0.49) to one on chain-of-thought optimization for ranking (0.94); the new abstract does not say chain-of-thought improves reasoning performance. These 3 claims account for VeriLit's extra unsupported claims.
- **4 Supported claims were dropped** after two failed retries, which removed one sub-question's only supported claim (coverage 99.0%).

**Annotator agreement.** The annotators agreed on all 30 shared items (raw agreement 1.000, Cohen's kappa 1.000), so no disagreements needed settling. Because 29 of the 30 were labeled Supported by both, this is weak evidence of agreement on the rare Insufficient and Contradicted labels; the shared sample contained only one such item.

**What this means.** With a generator constrained to abstract-stated claims, unsupported claims are rare (2.6%) and subtle, and the fine-tuned Verifier is not precise enough to catch them: its errors fall on supported claims (false rejections), which the feedback loop then sometimes "repairs" into unsupported ones. Verification would need a much more precise Verifier to pay off here; Sections 8 and 10 discuss how.

**VeriLit v2 on the same claims.** Replayed on the same 190 claims (`eval/runs_v2/`, `results/custom_eval_v2.json`), v2 presents 188 claims, of which 3.2% (6) are unsupported, against the baseline's 2.6% (5), with full evidence coverage. Passage scoring cut false rejections, so 7 claims were retried instead of 9 and 2 were dropped instead of 4; 5 retried claims ended verified and the labels confirm 4 of them. Only 1 claim moved to a paper that does not support it (against 3 for v1). The 5 unsupported originals all passed: the detail check caught none. v2 thus undoes most of v1's harm on this test set but, with so few errors to catch, cannot improve on the baseline.

### Stress test: a less careful generator

The main test cannot show what verification adds, because its generator makes almost no errors. We planned a second test before running it (`eval/STRESS_TEST.md`, committed before any of its claims were generated). It uses 10 of the 25 questions, drawn with a fixed seed and stratified by area, and a looser Claim Generator prompt of the kind a typical assistant uses: informative claims that may add the model's own knowledge. Everything else is unchanged, and the baseline, VeriLit v1 and VeriLit v2 run on the same 74 generated claims. The two annotators labeled the 101 resulting items (74 original claims and 27 final forms) together, agreeing on one label per item, so this round has no agreement score. Results are in `results/stress_v1.json` and `results/stress_v2.json`.

| System (74 claims, 38 sub-questions) | Claims presented | Unsupported-claim rate | Citation correctness | Evidence coverage |
| --- | ---: | ---: | ---: | ---: |
| Baseline | 74 | 33.8% (25) | 66.2% | 81.6% |
| VeriLit v1 | 70 | 22.9% (16) | 77.1% | 92.1% |
| VeriLit v2 | 74 | 20.3% (15) | 79.7% | 92.1% |

- **Verification removes 40% of unsupported claims.** v2 presents 15 unsupported claims against the baseline's 25. Claim by claim, v2 fixed 10 claims the baseline got wrong and made none worse (exact McNemar test, p = 0.002). No claim was contradicted; every error is a claim that goes beyond its abstract.
- **The feedback loop does the work.** v2 rejected 11 of the 25 unsupported claims and repaired 10 of them, by revision or by finding a paper that does support them. It also rejected 9 supported claims, and all 9 ended verified and still supported. All 20 retried claims ended verified, and the labels confirm 19 (95%). v1 dropped 4 claims and turned 2 supported claims into unsupported ones.
- **The detail check added little.** Against the labels, the accept decision's precision is 0.738 with passage scoring alone and 0.741 with the detail check, and 14 of the 25 unsupported claims passed both stages. These claims attach plausible background knowledge to a correct core, which neither the NLI model nor the LLM that wrote them flags.

**Taken together.** When the generator is careful, there is little for verification to catch, and a Verifier's false rejections can do more harm than its catches do good (v1 on the main test). When the generator is less careful, verification with a repair loop removes 40% of the unsupported claims without losing coverage. The remaining errors are claims that add unstated details, the case Section 10 targets.

## 8. Discussion and limitations

The Verifier is the component VeriLit depends on most, and its main risk is domain shift: it is trained on biomedical claims and applied to AI, ML, NLP and cybersecurity papers. An early example shows the failure mode. A claim stated word for word in a long AI abstract ("applying DPO to a Qwen2.5-0.5B generator reduces its hallucination rate from 85.5% to 37.7%") scored P(Supported) = 0.36 against the full abstract, below the threshold, but 0.89 against its best 3-sentence passage. On SciFact, passage scoring did not help overall (Section 5), but on the AI test set it would have avoided 7 of the 9 false rejections with no loss of precision (Section 7). Domain shift shows up in a second way too: the unsupported claims on AI papers are near-paraphrases that differ in one detail, which the Verifier accepted with high confidence.

Limitations:

- **Verifier precision.** Neither stage catches claims that add one plausible detail: all 5 such claims on the main test and 14 of 25 on the stress test passed. The detail check uses the same LLM that wrote the claims; a different, stronger judge model was not usable on the free tier (requests timed out).
- **Choices made after seeing the test set.** v2 was designed after the main test's error analysis. Its settings were chosen on SciFact, not on the test labels, but its main-test numbers are not an unbiased estimate. The stress test was planned before it ran, and v1 and v2 are both reported.
- **Stress-test labels.** The stress test was labeled jointly by both annotators rather than independently, so it has no agreement score, and it has only 74 claims from 10 questions.
- **Abstracts only.** Claims are checked against abstracts, so a claim correctly taken from a paper's body is marked Insufficient.
- **Faithfulness, not truth.** VeriLit checks that a claim matches its source, not that the paper's findings are correct.
- **Generator already constrained.** The Claim Generator is told to write only claims stated in an abstract, which lowers the baseline's error rate and therefore the visible gain from verification. This is a fair comparison, since both systems use the same prompt, but it means verification acts mainly as a safety net; the stress test measures the gain when the generator is less careful.
- **Small evaluation.** The validation set has only 47 Supported pairs, the custom test set has 195 labeled claims with only 9 unsupported ones (so the difference between systems rests on a few claims), the 30 shared items included only one non-Supported item, and the Verifier was trained with one seed (a second run differed by 0.02 macro-F1).
- **Free-tier limits.** Semantic Scholar's rate limits meant 24 of the 96 sub-questions were searched on arXiv only, so the paper pool varies between sub-questions. Gemini's free tier allows a few hundred requests a day, enough for about 70 questions.
- **LLM variation.** The LLM runs at temperature 0 and every reply is cached, so results are reproducible from the cache, but a fresh run with a newer model version could produce different claims.

## 9. Changes from the proposal

The system matches the proposed design; these details changed:

| Proposal | Final project | Why |
| --- | --- | --- |
| About 40 research questions | 25 questions | Time; the number of hand-labeled claims (about 200) stays in the proposed 150 to 200 range |
| Retriever: semantic search, keyword search as a comparison | Both implemented; semantic is the default | Semantic search had higher Recall@k at every cutoff (Section 6) |
| Verifier checks claims against evidence passages | Full abstract by default; best-passage scoring evaluated and recorded | Full abstract scored higher on validation and dev (Section 5) |
| LLM not specified | Gemini 3.5 Flash-Lite (free tier), Groq as fallback | No paid API available |
| Verifier: the fine-tuned NLI model | v1: the NLI model alone; v2: best-passage NLI scoring plus an LLM detail check, both reported | v1 missed every unsupported claim on the main test (Section 7); v2's choices made on SciFact (Section 5) |
| One custom test set | Plus a stress test with a less careful generator, planned before it ran | The main test had too few errors to measure what verification adds |

As the proposal stated, no numeric targets were set before measuring the baselines, and all results are reported.

## 10. Conclusion and future work

VeriLit shows that a small fine-tuned NLI model can act as a verification stage for an LLM research assistant: fine-tuning on SciFact lifts macro-F1 from 0.431 to 0.738, and calibration makes its confidence meaningful (ECE 0.062). On a hand-labeled AI test set with a careful generator, the first version did not reduce unsupported claims (4.3% against 2.6% without it): generation was already faithful, the Verifier missed the few subtle errors, and the feedback loop turned some false rejections into wrong citations. With a less careful generator, VeriLit v2 lowered the unsupported-claim rate from 33.8% to 20.3% and raised evidence coverage from 81.6% to 92.1%. Verification pays off in proportion to how often the generator errs, and its false rejections must be repaired, not dropped or re-cited blindly. Because reference numbers come from code and every claim cites one paper, each statement in the review can be traced to a checked source.

Future work:

- Fine-tune the Verifier on claims from AI and computer-science papers, including near-miss negatives (dropped conditions, swapped methods or numbers) like the ones it missed here, using the hand-labeled test set as a start.
- Use a different, stronger model than the generator for the detail check, and compare the fine-tuned Verifier with an LLM judge on a larger labeled set.
- Label the stress test independently by two annotators to measure agreement on the harder claims.
- Verify against full text (open-access PDFs) rather than abstracts only.
- Larger evaluations with more questions, several training seeds and a third annotator.
- Let the Synthesizer's own sentences be verified too, not only the claims it is given.

## References

*Checked against Crossref and OpenAlex on Nov 29, 2026.*

1. Lewis, P., Perez, E., Piktus, A., et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. *Advances in Neural Information Processing Systems 33 (NeurIPS 2020)*. [arXiv:2005.11401](https://arxiv.org/abs/2005.11401)
2. Gao, T., Yen, H., Yu, J., & Chen, D. (2023). Enabling Large Language Models to Generate Text with Citations. *Proceedings of EMNLP 2023*, 6465–6488. [doi:10.18653/v1/2023.emnlp-main.398](https://doi.org/10.18653/v1/2023.emnlp-main.398)
3. Thorne, J., Vlachos, A., Christodoulopoulos, C., & Mittal, A. (2018). FEVER: a Large-scale Dataset for Fact Extraction and VERification. *Proceedings of NAACL-HLT 2018*, 809–819. [doi:10.18653/v1/N18-1074](https://doi.org/10.18653/v1/N18-1074)
4. Wadden, D., Lin, S., Lo, K., Wang, L. L., van Zuylen, M., Cohan, A., & Hajishirzi, H. (2020). Fact or Fiction: Verifying Scientific Claims. *Proceedings of EMNLP 2020*, 7534–7550. [doi:10.18653/v1/2020.emnlp-main.609](https://doi.org/10.18653/v1/2020.emnlp-main.609)
5. Manakul, P., Liusie, A., & Gales, M. J. F. (2023). SelfCheckGPT: Zero-Resource Black-Box Hallucination Detection for Generative Large Language Models. *Proceedings of EMNLP 2023*, 9004–9017. [doi:10.18653/v1/2023.emnlp-main.557](https://doi.org/10.18653/v1/2023.emnlp-main.557)
6. Min, S., Krishna, K., Lyu, X., et al. (2023). FActScore: Fine-grained Atomic Evaluation of Factual Precision in Long Form Text Generation. *Proceedings of EMNLP 2023*, 12076–12100. [doi:10.18653/v1/2023.emnlp-main.741](https://doi.org/10.18653/v1/2023.emnlp-main.741)
7. He, P., Gao, J., & Chen, W. (2023). DeBERTaV3: Improving DeBERTa using ELECTRA-Style Pre-Training with Gradient-Disentangled Embedding Sharing. *International Conference on Learning Representations (ICLR 2023)*. [arXiv:2111.09543](https://arxiv.org/abs/2111.09543)
8. Guo, C., Pleiss, G., Sun, Y., & Weinberger, K. Q. (2017). On Calibration of Modern Neural Networks. *Proceedings of the 34th International Conference on Machine Learning (ICML 2017)*. [arXiv:1706.04599](https://arxiv.org/abs/1706.04599)
9. Xiao, S., Liu, Z., Zhang, P., Muennighoff, N., Lian, D., & Nie, J.-Y. (2024). C-Pack: Packed Resources For General Chinese Embeddings (the BGE embedding models). *Proceedings of SIGIR 2024*, 641–649. [doi:10.1145/3626772.3657878](https://doi.org/10.1145/3626772.3657878)

## Appendix A: Custom test questions

| ID | Area | Question |
| --- | --- | --- |
| Q01 | NLP | How does retrieval-augmented generation reduce hallucination in large language models? |
| Q02 | NLP | What methods are used to detect hallucinations in the outputs of large language models? |
| Q03 | NLP | How effective is chain-of-thought prompting for multi-step reasoning in language models? |
| Q04 | ML | What are the trade-offs of parameter-efficient fine-tuning methods such as LoRA compared with full fine-tuning? |
| Q05 | ML | How does knowledge distillation compress large neural networks while preserving accuracy? |
| Q06 | ML | What techniques make deep neural networks robust to adversarial examples? |
| Q07 | ML | How is federated learning used to train models while preserving data privacy? |
| Q08 | AI | How do vision transformers compare with convolutional neural networks for image classification? |
| Q09 | AI | What are the main approaches to explaining the predictions of black-box machine learning models? |
| Q10 | ML | How well do graph neural networks perform on molecular property prediction? |
| Q11 | NLP | How are large language models evaluated for factual accuracy? |
| Q12 | NLP | What approaches improve neural machine translation for low-resource languages? |
| Q13 | NLP | How well do multilingual pretrained language models perform zero-shot cross-lingual transfer? |
| Q14 | NLP | What methods are used to detect machine-generated text? |
| Q15 | NLP | How does instruction tuning affect the zero-shot abilities of language models? |
| Q16 | AI | How is reinforcement learning from human feedback used to align language models and what are its limitations? |
| Q17 | Cybersecurity | How are machine learning models used for network intrusion detection? |
| Q18 | Cybersecurity | How effective are deep learning methods for malware detection? |
| Q19 | Cybersecurity | What are prompt injection attacks on LLM-based applications and how can they be mitigated? |
| Q20 | Cybersecurity | How are large language models used to find vulnerabilities in source code? |
| Q21 | Cybersecurity | How can machine learning detect phishing websites and emails? |
| Q22 | Cybersecurity | What are membership inference attacks against machine learning models and what defenses exist? |
| Q23 | AI | How do mixture-of-experts architectures scale language models efficiently? |
| Q24 | ML | What techniques such as quantization reduce the inference cost of large language models? |
| Q25 | NLP | How do sentiment analysis models handle sarcasm and irony? |

## Appendix B: Labeling guide (summary)

Each claim is judged only against the abstract shown. **S** (Supported): the abstract states everything the claim says, with every number, dataset, model and direction of effect matching. **C** (Contradicted): the abstract states something incompatible, such as a different number or the opposite effect. **I** (Insufficient): the abstract does not state the claim or states only part of it; overgeneralized or hedged-to-certain claims are I. The full guide is [`eval/LABELING.md`](../eval/LABELING.md) in the repository.

## Appendix C: Reproducing the results

Code and data: [github.com/maryamasifaziz/verilit](https://github.com/maryamasifaziz/verilit). After `pip install -e .`:

1. `python scripts/download_scifact.py` and `python scripts/prepare_scifact.py` build the SciFact pairs.
2. `python scripts/eval_verifier.py` evaluates the off-the-shelf baseline.
3. `python scripts/finetune_verifier.py`, then `python scripts/calibrate_verifier.py`, train and calibrate the Verifier.
4. `python scripts/eval_retrieval.py` produces the Recall@k results.
5. `python scripts/run_eval_set.py` runs the custom test set; `python scripts/score_eval.py` scores it from the labels.
6. `python scripts/eval_detail_check.py --split val` (and `--split dev`) evaluates the detail check on SciFact.
7. `python scripts/replay_eval_set.py` re-runs verification on the test set with v2; `python scripts/score_eval.py --runs eval/runs_v2 --extra-labels eval/labels_v2 --out custom_eval_v2.json` scores it.
8. `python scripts/run_stress_test.py` runs the stress test; `python scripts/score_eval.py --labels eval/stress/labels --runs eval/stress/runs_v2 --out stress_v2.json` (and `runs_v1`) scores it.
9. `python app.py` opens the demo.
