"""Evaluate the LLM detail check on SciFact, alone and after the NLI Verifier.

The pipeline accepts a claim when the NLI Verifier's calibrated P(SUPPORTED) clears
the threshold and, with the detail check on, the LLM also finds every detail of the
claim in the abstract. This script measures that accept decision against the gold
SciFact labels (SUPPORTED vs. not), for NLI alone, the detail check alone and both.

    python scripts/eval_detail_check.py --split val
    python scripts/eval_detail_check.py --split dev

Needs the NLI predictions from eval_verifier.py (--calibrated, both evidence modes)
and an LLM key (see verilit/llm.py). Replies are cached, so a re-run is free.
Writes results/detail_check_<split>.json.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from verilit.agents import DetailChecker
from verilit.labels import SUPPORTED
from verilit.llm import LLM

ROOT = Path(__file__).resolve().parents[1]


def scores(accept: list[bool], gold: list[bool]) -> dict:
    tp = sum(a and g for a, g in zip(accept, gold))
    fp = sum(a and not g for a, g in zip(accept, gold))
    fn = sum(g and not a for a, g in zip(accept, gold))
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": round(p, 3), "recall": round(r, 3), "f1": round(2 * p * r / (p + r), 3) if p + r else 0.0,
            "accepted": tp + fp, "false_accepts": fp, "false_rejects": fn}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", default="val", choices=["val", "dev"])
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "processed" / "scifact")
    parser.add_argument("--abstract-preds", type=Path, help="predictions.jsonl from eval_verifier.py --evidence abstract")
    parser.add_argument("--passage-preds", type=Path, help="predictions.jsonl from eval_verifier.py --evidence passages")
    parser.add_argument("--threshold", type=float, default=0.7)
    parser.add_argument("--model", default=None, help="LLM for the detail check (default: the pipeline's LLM)")
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    args = parser.parse_args()

    default = {"dev": ("calibrated_dev", "calibrated_passages_dev"),
               "val": ("calibrated_val", "calibrated_passages_val")}[args.split]
    a_path = args.abstract_preds or args.results / default[0] / "predictions.jsonl"
    p_path = args.passage_preds or args.results / default[1] / "predictions.jsonl"

    with open(args.data / f"{args.split}.jsonl", encoding="utf-8") as fh:
        pairs = [json.loads(line) for line in fh if line.strip()]

    def load(path: Path) -> dict:
        with open(path, encoding="utf-8") as fh:
            return {(r["claim_id"], r["doc_id"]): r["probs"][SUPPORTED] for r in map(json.loads, fh)}

    p_abs, p_pas = load(a_path), load(p_path)
    keys = [(p["claim_id"], p["doc_id"]) for p in pairs]
    gold = [p["label"] == SUPPORTED for p in pairs]

    checker = DetailChecker(LLM(model=args.model))
    # SciFact's evidence text is "title abstract"; give the checker the abstract on its own.
    items = [(p["claim"], p["title"], p["evidence"][len(p["title"]):].strip()) for p in pairs]
    detail = checker.run_many(items)
    print(f"{len(pairs)} pairs, {checker.llm.requests} LLM requests ({checker.llm.cache_hits} cached)")

    t = args.threshold
    nli_abs = [p_abs[k] >= t for k in keys]
    nli_pas = [p_pas[k] >= t for k in keys]
    llm_ok = [d.supported for d in detail]
    rows = {
        "nli_abstract": scores(nli_abs, gold),
        "nli_passages": scores(nli_pas, gold),
        "detail_check_only": scores(llm_ok, gold),
        "nli_abstract+detail": scores([a and b for a, b in zip(nli_abs, llm_ok)], gold),
        "nli_passages+detail": scores([a and b for a, b in zip(nli_pas, llm_ok)], gold),
    }
    for name, m in rows.items():
        print(f"{name:<22} P {m['precision']:.3f}  R {m['recall']:.3f}  F1 {m['f1']:.3f}  "
              f"false accepts {m['false_accepts']:>3}  false rejects {m['false_rejects']:>3}")

    by_label = {}
    for p, ok in zip(pairs, llm_ok):
        by_label.setdefault(p["label"], []).append(ok)
    print("detail check 'supported' rate by gold label:",
          {k: round(sum(v) / len(v), 3) for k, v in by_label.items()})

    suffix = f"_{args.model}" if args.model else ""
    out = args.results / f"detail_check_{args.split}{suffix}.json"
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"split": args.split, "pairs": len(pairs), "threshold": t, "llm": checker.llm.model,
                   "accept_vs_supported": rows,
                   "detail_supported_rate_by_gold": {k: sum(v) / len(v) for k, v in by_label.items()}}, fh, indent=1)
    print(f"Saved {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
