"""Re-run verification on the saved test-set runs with the current pipeline settings.

Takes each eval/runs/<id>.json (the first, labeled run) and replays it: the same
sub-questions, papers and original claims, so the no-verification baseline is
unchanged, but verification, the feedback loop and the review are run again with
the current settings (by default: best-passage scoring plus the detail check).
Saves eval/runs_v2/<id>.json (+ .md).

Then it lists the claims VeriLit now presents that were never labeled (a claim the
feedback loop rewrote or moved to another paper) and writes a labeling sheet of
just those to eval/labels_v2/, the same sheet for every annotator so all of them
are double-labeled. Existing sheets are never overwritten.

    python scripts/replay_eval_set.py
    python scripts/replay_eval_set.py --evidence abstract --no-detail-check   # reproduces the first run
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

from verilit.pipeline import ROOT, Config, VeriLit, to_markdown

EVAL = ROOT / "eval"
SHEET_COLUMNS = ["item_id", "label", "notes", "claim", "paper_title", "paper_abstract", "paper_url", "question"]


def labeled_claims(labels_dir: Path) -> dict[tuple[str, str], str]:
    """(claim text, paper id) -> item id, for every item already in a labeling round."""
    out = {}
    for d in [labels_dir.parent / "labels", labels_dir]:
        path = d / "items.json"
        if path.exists():
            with open(path, encoding="utf-8") as fh:
                for it in json.load(fh)["items"]:
                    out[(it["text"].strip(), it["paper_id"])] = it["item_id"]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=Path, default=EVAL / "runs")
    parser.add_argument("--out", type=Path, default=EVAL / "runs_v2")
    parser.add_argument("--labels", type=Path, default=EVAL / "labels_v2")
    parser.add_argument("--evidence", default="passages", choices=["abstract", "passages"])
    parser.add_argument("--no-detail-check", action="store_true")
    parser.add_argument("--annotators", nargs="+", default=["maryam", "nimra"])
    parser.add_argument("--seed", type=int, default=13)
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    sources = sorted(args.runs.glob("Q*.json"))
    pipeline = None
    for path in sources:
        target = args.out / path.name
        if target.exists():
            continue
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
        if pipeline is None:
            pipeline = VeriLit(Config(max_claims=old["config"]["max_claims"], evidence=args.evidence,
                                      detail_check=not args.no_detail_check))
        print(f"== {path.stem}: {old['question']}")
        rec = pipeline.replay(old)
        rec["question_id"], rec["area"] = old.get("question_id", path.stem), old.get("area")
        rec["replayed_from"] = str(path.relative_to(ROOT))
        with open(target, "w", encoding="utf-8") as fh:
            json.dump(rec, fh, indent=1, ensure_ascii=False)
        with open(target.with_suffix(".md"), "w", encoding="utf-8") as fh:
            fh.write(to_markdown(rec))
        print(f"   {rec['stats']['verified']}/{rec['stats']['claims']} verified, "
              f"{rec['stats']['llm_requests']} LLM requests")

    # Claims VeriLit now presents that have no label yet.
    known = labeled_claims(args.labels)
    new, seen = [], set()
    runs = {}
    for path in sorted(args.out.glob("Q*.json")):
        with open(path, encoding="utf-8") as fh:
            runs[path.stem] = rec = json.load(fh)
        for c in rec["claims"]:
            f = c["final"]
            key = (f["text"].strip(), f["paper_id"])
            if c["status"] == "verified" and key not in known and key not in seen:
                seen.add(key)
                new.append({"item_id": f"{path.stem}-{c['id']}-v2", "qid": path.stem, "claim_id": c["id"],
                            "kind": "final_v2", "text": f["text"], "paper_id": f["paper_id"],
                            "annotators": args.annotators})
    print(f"\n{len(new)} presented claims need labels.")
    if not new:
        return
    args.labels.mkdir(parents=True, exist_ok=True)
    items_path = args.labels / "items.json"
    if items_path.exists():
        print(f"{items_path.relative_to(ROOT)} already exists; not overwriting the sheets.")
        return
    with open(items_path, "w", encoding="utf-8") as fh:
        json.dump({"annotators": args.annotators, "items": new}, fh, indent=1, ensure_ascii=False)
    for name in args.annotators:
        rows = list(new)
        random.Random(f"{args.seed}-{name}").shuffle(rows)
        with open(args.labels / f"labels_{name}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=SHEET_COLUMNS)
            w.writeheader()
            for it in rows:
                p = runs[it["qid"]]["papers"][it["paper_id"]]
                w.writerow({"item_id": it["item_id"], "label": "", "notes": "", "claim": it["text"],
                            "paper_title": p["title"], "paper_abstract": p["abstract"],
                            "paper_url": p.get("url") or "", "question": runs[it["qid"]]["question"]})
        print(f"Wrote {(args.labels / f'labels_{name}.csv').relative_to(ROOT)}")


if __name__ == "__main__":
    main()
