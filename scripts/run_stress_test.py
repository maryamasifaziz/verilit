"""Run the stress test planned in eval/STRESS_TEST.md and build its labeling sheet.

1. Draws the 10 questions (seed 2026, stratified by area).
2. Runs VeriLit v2 with the loose Claim Generator -> eval/stress/runs_v2/.
3. Replays those runs with the first version's settings -> eval/stress/runs_v1/.
4. Writes eval/stress/labels/: every original claim plus every presented final claim
   not labeled yet, the same rows for every annotator (in a different order each).

Resumable: finished questions are skipped. Existing sheets are never overwritten.

    python scripts/run_stress_test.py
Then label, and score each version:
    python scripts/score_eval.py --labels eval/stress/labels --runs eval/stress/runs_v1 --out stress_v1.json
    python scripts/score_eval.py --labels eval/stress/labels --runs eval/stress/runs_v2 --out stress_v2.json
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from pathlib import Path

from verilit.pipeline import ROOT, Config, VeriLit, to_markdown

EVAL = ROOT / "eval"
STRESS = EVAL / "stress"
SHEET_COLUMNS = ["item_id", "label", "notes", "claim", "paper_title", "paper_abstract", "paper_url", "question"]
DRAW = [("NLP", 3), ("ML", 3), ("Cybersecurity", 2), ("AI", 2)]


def draw_questions(path: Path, seed: int = 2026) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("question", "").strip()]
    rng = random.Random(seed)
    picked = []
    for area, n in DRAW:
        ids = [r["id"] for r in rows if r["area"] == area]
        picked += sorted(rng.sample(ids, n))
    return [r for r in rows if r["id"] in picked]


def save(rec: dict, path: Path) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(rec, fh, indent=1, ensure_ascii=False)
    with open(path.with_suffix(".md"), "w", encoding="utf-8") as fh:
        fh.write(to_markdown(rec))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--annotators", nargs="+", default=["maryam", "nimra"])
    parser.add_argument("--max-claims", type=int, default=2)
    args = parser.parse_args()

    questions = draw_questions(EVAL / "questions.csv")
    print("Questions:", ", ".join(q["id"] for q in questions))
    v2_dir, v1_dir, labels_dir = STRESS / "runs_v2", STRESS / "runs_v1", STRESS / "labels"
    v2_dir.mkdir(parents=True, exist_ok=True)
    v1_dir.mkdir(parents=True, exist_ok=True)

    v2 = v1 = None
    for q in questions:
        path = v2_dir / f"{q['id']}.json"
        if not path.exists():
            v2 = v2 or VeriLit(Config(max_claims=args.max_claims, generator_style="loose"))
            print(f"== v2 {q['id']}: {q['question']}")
            rec = v2.run(q["question"])
            rec["question_id"], rec["area"] = q["id"], q["area"]
            save(rec, path)
        out = v1_dir / f"{q['id']}.json"
        if not out.exists():
            with open(path, encoding="utf-8") as fh:
                rec = json.load(fh)
            v1 = v1 or VeriLit(Config(max_claims=args.max_claims, generator_style="loose",
                                      evidence="abstract", detail_check=False))
            print(f"== v1 replay {q['id']}")
            old = v1.replay(rec)
            old["question_id"], old["area"] = q["id"], q["area"]
            old["replayed_from"] = str(path.relative_to(ROOT))
            save(old, out)

    runs = {}
    for name, folder in (("v2", v2_dir), ("v1", v1_dir)):
        for q in questions:
            with open(folder / f"{q['id']}.json", encoding="utf-8") as fh:
                runs[(name, q["id"])] = json.load(fh)

    items, seen = [], set()
    for q in questions:  # originals (identical in both versions)
        for c in runs[("v2", q["id"])]["claims"]:
            key = (c["original"]["text"].strip(), c["original"]["paper_id"])
            seen.add(key)
            items.append({"item_id": f"{q['id']}-{c['id']}-o", "qid": q["id"], "claim_id": c["id"],
                          "kind": "original", "text": c["original"]["text"], "paper_id": c["original"]["paper_id"],
                          "annotators": args.annotators})
    for (name, qid), rec in runs.items():  # presented final forms that differ
        for c in rec["claims"]:
            key = (c["final"]["text"].strip(), c["final"]["paper_id"])
            if c["status"] == "verified" and key not in seen:
                seen.add(key)
                items.append({"item_id": f"{qid}-{c['id']}-{name}", "qid": qid, "claim_id": c["id"],
                              "kind": f"final_{name}", "text": c["final"]["text"],
                              "paper_id": c["final"]["paper_id"], "annotators": args.annotators})
    n_orig = sum(it["kind"] == "original" for it in items)
    print(f"\n{len(items)} rows to label: {n_orig} original claims, {len(items) - n_orig} final forms.")

    labels_dir.mkdir(parents=True, exist_ok=True)
    if (labels_dir / "items.json").exists():
        print("eval/stress/labels/items.json already exists; not overwriting the sheets.")
        return
    with open(labels_dir / "items.json", "w", encoding="utf-8") as fh:
        json.dump({"annotators": args.annotators, "items": items}, fh, indent=1, ensure_ascii=False)
    papers = {}
    for rec in runs.values():
        papers.update(rec["papers"])
    questions_by_id = {q["id"]: q["question"] for q in questions}
    for name in args.annotators:
        rows = list(items)
        random.Random(f"stress-{name}").shuffle(rows)
        with open(labels_dir / f"labels_{name}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=SHEET_COLUMNS)
            w.writeheader()
            for it in rows:
                p = papers[it["paper_id"]]
                w.writerow({"item_id": it["item_id"], "label": "", "notes": "", "claim": it["text"],
                            "paper_title": p["title"], "paper_abstract": p["abstract"],
                            "paper_url": p.get("url") or "", "question": questions_by_id[it["qid"]]})
        print(f"Wrote eval/stress/labels/labels_{name}.csv")


if __name__ == "__main__":
    main()
