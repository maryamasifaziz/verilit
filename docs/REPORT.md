# VeriLit: Self-Verifying Multi-Agent Research Assistant

Project report · Maryam Asif (23k-0505), Nimra Ashraf (23k-0867) · Nov 30, 2026

## Abstract

LLM research assistants often cite papers that do not support their claims. VeriLit is a five-agent assistant that checks every claim against the abstract of the paper it cites, and retries or drops the claims that fail. Its Verifier, DeBERTa-v3-small fine-tuned on SciFact, raises macro-F1 from 0.431 to 0.738, and temperature scaling lowers its calibration error to 0.062. On 25 hand-labeled AI research questions the claim generator was already 97.4% faithful, and verification brought no gain. In a stress test planned in advance, with a less careful generator, VeriLit cut unsupported claims from 33.8% to 20.3% (p = 0.002) and raised evidence coverage from 81.6% to 92.1%.

## 1. Introduction

A literature review is only as reliable as its citations. LLM assistants write fluent summaries, but also claims the cited paper does not state: a wrong number, an overgeneralized result, or a finding attributed to the wrong study. VeriLit adds a verification stage between generation and the final review. Every claim cites one paper, a fine-tuned natural language inference (NLI) model checks it against that paper's abstract, and claims that fail are re-retrieved, revised or dropped. We contribute (1) a five-agent pipeline with a verification feedback loop that runs on free-tier services, (2) a calibrated Verifier trained on SciFact, and (3) an evaluation against a no-verification baseline on hand-labeled claims, including a stress test. Code, data, results and a demo are at [github.com/maryamasifaziz/verilit](https://github.com/maryamasifaziz/verilit).

## 2. Related work

Retrieval-augmented generation grounds outputs in retrieved documents [1] but does not stop unsupported statements, and citation benchmarks show that models often cite sources that do not support the sentence [2]. Claim verification labels a claim Supported, Refuted or Not Enough Info against evidence [3]; SciFact applies this to scientific claims and abstracts [4], and we use it to train and test the Verifier. SelfCheckGPT [5] and FActScore [6] detect hallucinations through self-consistency and atomic facts; like FActScore, VeriLit checks atomic claims, but against the source each claim cites. The Verifier fine-tunes DeBERTa-v3 [7] and is calibrated by temperature scaling [8]; retrieval uses BGE embeddings [9], BM25 and reciprocal rank fusion [10].

## 3. System design

![Figure 1: VeriLit workflow](figures/fig1-workflow.png)

*Figure 1 · VeriLit workflow: 5 agents and a retry loop of at most 2.*

- **Planner** (LLM) splits the question into 3 to 4 sub-questions, each with a keyword search query.
- **Retriever** searches Semantic Scholar (20 results) and arXiv (10) and keeps the 5 papers that rank highest against the sub-question (BGE semantic search by default; BM25 or hybrid optional).
- **Claim Generator** (LLM) writes up to 3 atomic claims per sub-question, each citing exactly one paper.
- **Verifier** accepts a claim when its calibrated NLI probability of Supported is at least 0.7. VeriLit v2 scores the best 3-sentence passage, then an LLM detail check confirms that every number, name and condition in the claim is in the abstract.
- **Synthesizer** (LLM) writes a 250 to 400 word review from verified claims only.

A rejected claim is retried at most twice. It is either re-retrieved (the claim itself is searched and the top 3 new papers checked; v2 moves the claim only if it passes every check there) or revised to state only what the abstract says. A claim that still fails is marked unverified and left out. Reference numbers are assigned by code, so the LLM cannot invent a citation. The LLM is Gemini 3.5 Flash-Lite on its free tier, and every reply is cached, so runs are reproducible. The baseline runs the same pipeline without the Verifier and loop.

## 4. Component evaluation

**Verifier.** SciFact claims are paired with their cited abstracts, with labels mapped to Supported, Contradicted and Insufficient; we hold out 15% of the training claims for validation and use the dev split (340 pairs) as the test set. We fine-tuned for 5 epochs (learning rate 2e-5) and fitted the temperature on validation.

| Verifier (SciFact dev, 340 pairs) | Accuracy | Macro-F1 | ECE |
| --- | ---: | ---: | ---: |
| Off-the-shelf NLI | 0.482 | 0.431 | 0.458 |
| Fine-tuned | 0.756 | 0.738 | 0.161 |
| Fine-tuned + calibrated (T = 1.908) | 0.756 | 0.738 | 0.062 |

*Table 1 · Verifier on SciFact dev. A second training run differed by 0.02 macro-F1.*

For the accept decision, the full-abstract Verifier of v1 has precision 0.863 and recall 0.638 on dev. v2 (best passage, then the detail check) reaches 0.944 and 0.609, cutting false accepts from 14 to 5. v2's settings were chosen on SciFact validation after the error analysis in Section 5.

**Retrieval.** Each dev claim with evidence (188 claims, 209 gold abstracts) searches all 5,183 SciFact abstracts. Recall@k is the share of gold abstracts in the top k.

| Ranker | R@1 | R@5 | R@10 |
| --- | ---: | ---: | ---: |
| BM25 | 0.656 | 0.828 | 0.909 |
| Semantic (bge-small-en-v1.5) | 0.699 | 0.866 | 0.943 |
| Hybrid (reciprocal rank fusion) | 0.670 | 0.880 | 0.938 |

*Table 2 · Retrieval on SciFact dev.*

Semantic search beats BM25 at every cutoff. Hybrid search is best at the pipeline's cutoff of 5 but worse at 1; because this split is also our test set, semantic stays the default and hybrid is an option.

## 5. Full-system evaluation

**Setup.** The main test has 25 questions across AI, ML, NLP and cybersecurity, with 190 claims. The stress test, planned and committed before it ran, uses 10 of those questions with a looser generator prompt that lets the model add its own knowledge, giving 74 claims. The baseline presents every generated claim; VeriLit presents the claims it verified, in their final form. Two annotators labeled each claim against its cited abstract. On the main test, 30 items were labeled by both, with full agreement (Cohen's kappa 1.0, though 29 of the 30 were Supported); the stress test was labeled jointly.

| System | Main: unsupported | Main: coverage | Stress: unsupported | Stress: coverage |
| --- | ---: | ---: | ---: | ---: |
| Baseline (no verification) | 2.6% | 100% | 33.8% | 81.6% |
| VeriLit v1 | 4.3% | 99.0% | 22.9% | 92.1% |
| VeriLit v2 | 3.2% | 100% | 20.3% | 92.1% |

*Table 3 · Unsupported = share of presented claims labeled Contradicted or Insufficient. Coverage = share of sub-questions with at least one presented Supported claim.*

**Main test: no gain.** 185 of the 190 claims were already Supported. The Verifier accepted all 5 unsupported claims (P(Supported) 0.88 to 0.95): near-paraphrases that change one detail, such as a dropped condition, a dataset the abstract does not name, or ante-hoc methods called post-hoc. It also rejected 9 Supported claims, and re-retrieval moved 3 of them to papers that do not support them, which is why v1 does worse than the baseline. v2 reduces this harm (7 retries, 1 bad move) but cannot beat a 2.6% baseline.

**Stress test: verification helps.** v2 presents 15 unsupported claims against the baseline's 25. It repaired 10 of the baseline's errors, by revision or by finding a supporting paper, and made none worse (exact McNemar test, p = 0.002). All 20 retried claims ended verified, and the labels confirm 19. The detail check added little (precision 0.738 to 0.741): 14 unsupported claims, which attach plausible background knowledge to a correct core, passed both stages.

## 6. Limitations

- Neither stage catches claims that change one plausible detail, and the detail check uses the same LLM that wrote the claims.
- v2 was designed after the main test's error analysis, though its settings were chosen on SciFact. The stress test was planned in advance, but it is small (74 claims) and was labeled jointly.
- Claims are checked against abstracts only, and for faithfulness to the source, not for truth.
- Free-tier rate limits meant 24 of the 96 main-test sub-questions were searched on arXiv only.

## 7. Conclusion

A small fine-tuned NLI model can serve as a calibrated verification stage, but its value depends on how often the generator errs. With a careful generator there was little to catch and false rejections did harm; with a less careful one, verification with a repair loop cut unsupported claims by 40% without losing coverage. Future work: train the Verifier on near-miss negatives from computer-science papers, use a different and stronger model for the detail check, verify against full text, and label larger test sets independently. A longer version of this report, with the full error analysis, is in `docs/REPORT_extended.md`.

## References

1. Lewis, P., Perez, E., Piktus, A., et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. *NeurIPS 2020*. [arXiv:2005.11401](https://arxiv.org/abs/2005.11401)
2. Gao, T., Yen, H., Yu, J., & Chen, D. (2023). Enabling Large Language Models to Generate Text with Citations. *EMNLP 2023*, 6465–6488. [doi:10.18653/v1/2023.emnlp-main.398](https://doi.org/10.18653/v1/2023.emnlp-main.398)
3. Thorne, J., Vlachos, A., Christodoulopoulos, C., & Mittal, A. (2018). FEVER: a Large-scale Dataset for Fact Extraction and VERification. *NAACL-HLT 2018*, 809–819. [doi:10.18653/v1/N18-1074](https://doi.org/10.18653/v1/N18-1074)
4. Wadden, D., Lin, S., Lo, K., Wang, L. L., van Zuylen, M., Cohan, A., & Hajishirzi, H. (2020). Fact or Fiction: Verifying Scientific Claims. *EMNLP 2020*, 7534–7550. [doi:10.18653/v1/2020.emnlp-main.609](https://doi.org/10.18653/v1/2020.emnlp-main.609)
5. Manakul, P., Liusie, A., & Gales, M. J. F. (2023). SelfCheckGPT: Zero-Resource Black-Box Hallucination Detection for Generative Large Language Models. *EMNLP 2023*, 9004–9017. [doi:10.18653/v1/2023.emnlp-main.557](https://doi.org/10.18653/v1/2023.emnlp-main.557)
6. Min, S., Krishna, K., Lyu, X., et al. (2023). FActScore: Fine-grained Atomic Evaluation of Factual Precision in Long Form Text Generation. *EMNLP 2023*, 12076–12100. [doi:10.18653/v1/2023.emnlp-main.741](https://doi.org/10.18653/v1/2023.emnlp-main.741)
7. He, P., Gao, J., & Chen, W. (2023). DeBERTaV3: Improving DeBERTa using ELECTRA-Style Pre-Training with Gradient-Disentangled Embedding Sharing. *ICLR 2023*. [arXiv:2111.09543](https://arxiv.org/abs/2111.09543)
8. Guo, C., Pleiss, G., Sun, Y., & Weinberger, K. Q. (2017). On Calibration of Modern Neural Networks. *ICML 2017*. [arXiv:1706.04599](https://arxiv.org/abs/1706.04599)
9. Xiao, S., Liu, Z., Zhang, P., Muennighoff, N., Lian, D., & Nie, J.-Y. (2024). C-Pack: Packed Resources For General Chinese Embeddings. *SIGIR 2024*, 641–649. [doi:10.1145/3626772.3657878](https://doi.org/10.1145/3626772.3657878)
10. Cormack, G. V., Clarke, C. L. A., & Buettcher, S. (2009). Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods. *SIGIR 2009*, 758–759. [doi:10.1145/1571941.1572114](https://doi.org/10.1145/1571941.1572114)
