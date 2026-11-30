# Demo video narration

For `docs/VeriLit_Demo.mp4` (1:46). About 260 words at a calm pace (about 150 words a minute).
Each block starts at the time shown; if a line runs long, let the next one start a second late.
The middle of the run plays at 3× speed, so the narration there describes the agents rather
than following every step.

| Time | On screen | Narration |
|---|---|---|
| 0:00 | Title card | "This is VeriLit, a research assistant that checks every claim against the paper it cites before the claim reaches the review." |
| 0:05 | Ask page, then Settings | "You ask a research question. In Settings you can choose the acceptance threshold, the number of retries, the retrieval method, and how the Verifier reads the evidence, including an extra detail check." |
| 0:15 | Baseline checkbox caption | "We also run a baseline: the same pipeline with no verification, so we can compare the two." |
| 0:19 | Typing the question, Run | "Let's ask how effective chain-of-thought prompting is for multi-step reasoning." |
| 0:23 | Stepper and live log (3× speed) | "Five agents work in turn. The Planner splits the question into sub-questions. The Retriever searches Semantic Scholar and arXiv and ranks papers by meaning. The Claim Generator writes short claims, each citing exactly one paper. Then the Verifier, a DeBERTa model we fine-tuned on SciFact, checks every claim against its paper's abstract." |
| 0:41 | Baseline running | "Claims that fail are retried, by finding a better paper or rewriting the claim. Now the baseline runs, with nothing checked." |
| 0:50 | Review and claim cards | "The review is written only from verified claims, and reference numbers are assigned by code, so the model can't invent a citation. Each claim shows its confidence against the 0.7 threshold." |
| 1:01 | Verification trail opened | "Open any claim to see how it was checked: the Verifier's score, the score on the best passage, and the result of the detail check." |
| 1:12 | Baseline view | "The baseline uses the same papers and claims, but nothing is checked, so any unsupported claim goes straight into the review." |
| 1:24 | Saved runs, filtering for "stress" | "Saved runs hold our two test sets. Opening one calls no API." |
| 1:30 | Stress-test run | "On our main test the claims were already accurate, so there was little to catch. In a stress test with a less careful generator, VeriLit cut unsupported claims from 33.8 to 20.3 percent." |
| 1:41 | End card | "VeriLit, by Maryam Asif and Nimra Ashraf. Thank you." |

## Recording tips

- Read the whole script once against the video before recording; aim to finish each line a
  beat before the next caption changes.
- One way to add the voice: open the video in Clipchamp (built into Windows) or CapCut, record
  the voice-over there while the video plays, and export as MP4.
- To split it between you: Maryam reads 0:00–0:50 and Nimra reads 0:50 to the end, or the
  other way round.
