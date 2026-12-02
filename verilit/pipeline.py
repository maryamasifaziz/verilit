"""The VeriLit pipeline: question → Planner → Retriever → Claim Generator → Verifier → Synthesizer.

Verification has two stages: the fine-tuned NLI Verifier, then (with
detail_check on) an LLM check that every detail of an NLI-accepted claim is
stated in the abstract. A claim is accepted only if it passes both.

Claims that are not accepted go through the feedback loop, up to max_retries
times:
  * INSUFFICIENT per the NLI model (no support in the cited abstract) →
    re-retrieve: search for the claim itself and check it against the best new
    papers; the claim moves to a new paper only if it passes both stages there;
  * CONTRADICTED, a detail the detail check found unstated, or still
    insufficient after re-retrieval → revise: the LLM rewrites the claim to say
    only what the abstract states (told which detail was unstated, if any).
A claim still not accepted after the limit is marked unverified: it is listed
in the report but not used in the review.

With verify=False the pipeline is the no-verification baseline from the
proposal: same LLM, same papers, same claims, no Verifier and no loop.

run() returns a JSON-ready record of everything (sub-questions, papers, every
claim with all its attempts, the review, stats); to_markdown() renders it.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from verilit.agents import (
    INSUFFICIENT, SUPPORTED, ClaimGenerator, DetailChecker, DetailVerdict, Planner, Retriever, SubQuestion,
    Synthesizer, Verdict, Verifier,
)
from verilit.llm import LLM
from verilit.sources import Paper, PaperSearch

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Config:
    verify: bool = True  # False = the no-verification baseline
    retriever: str = "semantic"  # or "bm25" or "hybrid"
    papers_per_question: int = 5
    max_sub_questions: int = 4
    max_claims: int = 3  # per sub-question
    max_retries: int = 2  # feedback-loop attempts per claim
    threshold: float = 0.7  # accept a claim when calibrated P(SUPPORTED) >= threshold
    evidence: str = "passages"  # Verifier scores the best 3-sentence window ("passages") or the full abstract
    detail_check: bool = True  # second stage: the LLM checks every detail of NLI-accepted claims
    generator_style: str = "strict"  # "loose" only for the stress test (eval/STRESS_TEST.md)
    verifier_path: str = str(ROOT / "models" / "verifier")


def _accepted(v: Verdict | None, d: DetailVerdict | None) -> bool:
    """Accepted = the NLI Verifier accepts and, if it ran, the detail check agrees."""
    return bool(v and v.accepted and (d is None or d.supported))


def _label(v: Verdict | None, d: DetailVerdict | None) -> str | None:
    if v is None:
        return None
    if v.accepted and d is not None and not d.supported:
        return INSUFFICIENT  # the NLI model accepted it, but a detail is not stated
    return SUPPORTED if _accepted(v, d) else v.label


def _attempt(action: str, text: str | None, paper_id: str, v: Verdict | None,
             d: DetailVerdict | None = None) -> dict:
    return {
        "action": action,
        "text": text,
        "paper_id": paper_id,
        "label": _label(v, d),
        "raw_label": v.raw_label if v else None,
        "confidence": round(v.confidence, 4) if v else None,
        "p_supported": round(v.p_supported, 4) if v else None,
        "nli_accepted": v.accepted if v else False,
        "detail_supported": d.supported if d else None,
        "detail_issue": d.issue if d else None,
        "accepted": _accepted(v, d),
        "alt_p_supported": round(v.alt_p_supported, 4) if v and v.alt_p_supported is not None else None,
    }


class VeriLit:
    def __init__(self, config: Config | None = None, llm: LLM | None = None,
                 search: PaperSearch | None = None, verbose: bool = True, log_fn=print):
        self.config = config or Config()
        self.verbose = verbose
        self.log_fn = log_fn  # where progress messages go (print, or e.g. the demo UI)
        self.llm = llm or LLM()
        self.search = search or PaperSearch(verbose=verbose)
        c = self.config
        self.planner = Planner(self.llm, c.max_sub_questions)
        self.retriever = Retriever(self.search, c.retriever, c.papers_per_question)
        self.generator = ClaimGenerator(self.llm, c.max_claims, c.generator_style)
        self.verifier = Verifier(c.verifier_path, c.threshold, c.evidence) if c.verify else None
        self.detail = DetailChecker(self.llm) if c.verify and c.detail_check else None
        self.synthesizer = Synthesizer(self.llm)

    def reconfigure(self, config: Config) -> None:
        """Apply new per-run settings without reloading any model (used by the demo server)."""
        if config.verify != (self.verifier is not None) or config.verifier_path != self.config.verifier_path:
            raise ValueError("reconfigure can't switch verification on/off or change the Verifier; make a new VeriLit")
        self.config = config
        self.planner.max_sub_questions = config.max_sub_questions
        self.retriever.method = config.retriever
        self.retriever.k = config.papers_per_question
        self.generator.max_claims = config.max_claims
        if self.verifier is not None:
            self.verifier.threshold = config.threshold
            self.verifier.set_evidence(config.evidence)
            self.detail = DetailChecker(self.llm) if config.detail_check else None

    def log(self, msg: str) -> None:
        if self.verbose:
            self.log_fn(msg)

    # -- main entry point ----------------------------------------------------

    def run(self, question: str) -> dict:
        start = time.time()
        llm_before, hits_before = self.llm.requests, self.llm.cache_hits
        search_before = dict(self.search.requests)
        papers: dict[str, Paper] = {}

        self.log("Planner: splitting the question ...")
        sub_questions = self.planner.run(question)
        by_id = {sq.sq_id: sq for sq in sub_questions}

        claims: list[dict] = []
        sq_records = []
        for sq in sub_questions:
            self.log(f"{sq.sq_id}: {sq.question}")
            found = self.retriever.run(sq)
            papers.update({p.paper_id: p for p in found})
            self.log(f"  Retriever: {len(found)} papers")
            generated = self.generator.run(sq, found)
            self.log(f"  Claim Generator: {len(generated)} claims")
            sq_records.append({**asdict(sq), "paper_ids": [p.paper_id for p in found]})
            for c in generated:
                claims.append({
                    "id": f"C{len(claims) + 1}",
                    "sub_question": sq.sq_id,
                    "original": {"text": c.text, "paper_id": c.paper_id},
                    "attempts": [],
                    "final": {"text": c.text, "paper_id": c.paper_id, "label": None, "confidence": None},
                    "status": "unchecked",
                })

        return self._finish(question, sub_questions, sq_records, claims, papers,
                            start, llm_before, hits_before, search_before)

    def replay(self, record: dict) -> dict:
        """Re-run verification and synthesis on a saved run's sub-questions, papers and original claims.

        Planning, retrieval and claim generation are taken from the record unchanged, so a change to
        the verification stage can be compared on exactly the same claims (the feedback loop's
        re-retrieval still searches, through the cache).
        """
        start = time.time()
        llm_before, hits_before = self.llm.requests, self.llm.cache_hits
        search_before = dict(self.search.requests)
        papers = {pid: Paper.from_dict(d) for pid, d in record["papers"].items()}
        sub_questions = [SubQuestion(sq["sq_id"], sq["question"], sq["search_query"]) for sq in record["sub_questions"]]
        sq_records = [dict(sq) for sq in record["sub_questions"]]
        claims = [{
            "id": c["id"], "sub_question": c["sub_question"], "original": dict(c["original"]), "attempts": [],
            "final": {**c["original"], "label": None, "confidence": None}, "status": "unchecked",
        } for c in record["claims"]]
        self.log(f"Replaying {len(claims)} claims from the saved run ...")
        return self._finish(record["question"], sub_questions, sq_records, claims, papers,
                            start, llm_before, hits_before, search_before)

    def _finish(self, question, sub_questions, sq_records, claims, papers,
                start, llm_before, hits_before, search_before) -> dict:
        by_id = {sq.sq_id: sq for sq in sub_questions}
        if self.verifier is not None:
            self.log("Verifier: checking claims ...")
            first = [self.verifier.run(r["original"]["text"], papers[r["original"]["paper_id"]]) for r in claims]
            details: list[DetailVerdict | None] = [None] * len(claims)
            if self.detail is not None:
                todo = [i for i, v in enumerate(first) if v.accepted]
                if todo:
                    self.log(f"Detail check: {len(todo)} claims the NLI model accepted ...")
                    items = []
                    for i in todo:
                        p = papers[claims[i]["original"]["paper_id"]]
                        items.append((claims[i]["original"]["text"], p.title, p.abstract))
                    for i, d in zip(todo, self.detail.run_many(items)):
                        details[i] = d
            for rec, v, d in zip(claims, first, details):
                self._verify(rec, by_id[rec["sub_question"]], papers, v, d)
                f = rec["final"]
                self.log(f"  {rec['id']} {rec['status']:<10} {f['label'] or '':<12} "
                         f"(retries: {len(rec['attempts']) - 1}) {f['text'][:70]}")

        used = [c for c in claims if c["status"] in ("verified", "unchecked")]
        ref_of: dict[str, int] = {}
        for c in used:
            ref_of.setdefault(c["final"]["paper_id"], len(ref_of) + 1)
        references = [{"n": n, "paper_id": pid, "citation": papers[pid].citation()} for pid, n in ref_of.items()]
        gaps = [sq.question for sq in sub_questions if not any(c["sub_question"] == sq.sq_id for c in used)]

        self.log("Synthesizer: writing the review ...")
        review = self.synthesizer.run(
            question, sub_questions,
            [(c["final"]["text"], ref_of[c["final"]["paper_id"]], c["sub_question"]) for c in used], gaps,
        )
        cited = {int(n) for group in re.findall(r"\[([\d,\s]+)\]", review) for n in re.findall(r"\d+", group)}
        invalid = sorted(cited - set(ref_of.values()))

        retried = [c for c in claims if len(c["attempts"]) > 1]
        stats = {
            "claims": len(claims),
            "verified": sum(c["status"] == "verified" for c in claims),
            "unverified": sum(c["status"] == "unverified" for c in claims),
            "unchecked": sum(c["status"] == "unchecked" for c in claims),
            "verified_first_try": sum(c["status"] == "verified" and len(c["attempts"]) == 1 for c in claims),
            "claims_retried": len(retried),
            "retry_successes": sum(c["status"] == "verified" for c in retried),
            "total_retries": sum(len(c["attempts"]) - 1 for c in retried),
            "sub_questions_covered": len(sub_questions) - len(gaps),
            "sub_questions": len(sub_questions),
            "invalid_citations_in_review": invalid,
            "llm_requests": self.llm.requests - llm_before,
            "llm_cache_hits": self.llm.cache_hits - hits_before,
            "search_requests": {k: self.search.requests[k] - search_before[k] for k in search_before},
            "seconds": round(time.time() - start, 1),
        }
        return {
            "question": question,
            "mode": "verilit" if self.verifier is not None else "baseline",
            "config": asdict(self.config),
            "llm": {"provider": self.llm.provider, "model": self.llm.model},
            "sub_questions": sq_records,
            "claims": claims,
            "references": references,
            "evidence_gaps": gaps,
            "review": review,
            "stats": stats,
            "papers": {pid: p.to_dict() for pid, p in papers.items()},
        }

    # -- the feedback loop ---------------------------------------------------

    def _check(self, text: str, paper: Paper) -> tuple[Verdict, DetailVerdict | None]:
        v = self.verifier.run(text, paper)
        d = self.detail.run(text, paper) if self.detail is not None and v.accepted else None
        return v, d

    def _verify(self, rec: dict, sq: SubQuestion, papers: dict[str, Paper],
                v: Verdict, d: DetailVerdict | None) -> None:
        """Feedback loop for one claim, starting from its first verdict (v, d)."""
        text, pid = rec["original"]["text"], rec["original"]["paper_id"]
        rec["attempts"].append(_attempt("initial", text, pid, v, d))
        re_retrieved = False
        retries = 0
        while not _accepted(v, d) and retries < self.config.max_retries:
            retries += 1
            detail_failed = v.accepted and d is not None and not d.supported
            if v.label == INSUFFICIENT and not detail_failed and not re_retrieved:
                re_retrieved = True
                candidates = self.retriever.find_evidence(text, exclude={pid})
                if candidates:
                    papers.update({p.paper_id: p for p in candidates})
                    verdicts = self.verifier.run_many(text, candidates)
                    best = max(range(len(candidates)), key=lambda i: verdicts[i].p_supported)
                    bv = verdicts[best]
                    bd = self.detail.run(text, candidates[best]) if self.detail is not None and bv.accepted else None
                    rec["attempts"].append(_attempt("re-retrieve", text, candidates[best].paper_id, bv, bd))
                    # A claim moves to a new paper only if it passes every check there; otherwise
                    # it stays with the paper it was written from and is revised against that.
                    if _accepted(bv, bd):
                        pid, v, d = candidates[best].paper_id, bv, bd
                    continue
            new_text = self.generator.revise(sq, text, papers[pid], _label(v, d),
                                             d.issue if detail_failed else None)
            if not new_text:
                rec["attempts"].append(_attempt("revise", None, pid, None))
                break
            text = new_text
            v, d = self._check(text, papers[pid])
            rec["attempts"].append(_attempt("revise", text, pid, v, d))
        rec["final"] = {"text": text, "paper_id": pid, "label": _label(v, d), "confidence": round(v.confidence, 4)}
        rec["status"] = "verified" if _accepted(v, d) else "unverified"


# -- report ------------------------------------------------------------------


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ")


def to_markdown(record: dict) -> str:
    papers = {pid: Paper.from_dict(d) for pid, d in record["papers"].items()}
    ref_of = {r["paper_id"]: r["n"] for r in record["references"]}
    s = record["stats"]
    mode = "VeriLit (with verification)" if record["mode"] == "verilit" else "Baseline (no verification)"
    out = [
        f"# {record['question']}",
        "",
        f"*{mode} · {record['llm']['provider']} {record['llm']['model']} · "
        f"{s['claims']} claims, {s['verified']} verified, {s['unverified']} unverified · {s['seconds']:.0f} s*",
        "",
        "## Literature review",
        "",
        record["review"],
        "",
        "## References",
        "",
        *[f"[{r['n']}] {r['citation']}" + "  " for r in record["references"]],
    ]
    if record["mode"] == "verilit":
        out += [
            "",
            "## Claim verification",
            "",
            "| | Claim | Source | Verdict | Confidence | Retries |",
            "|---|---|---|---|---:|---:|",
        ]
        for c in record["claims"]:
            f = c["final"]
            src = f"[{ref_of[f['paper_id']]}]" if f["paper_id"] in ref_of else _cell(papers[f["paper_id"]].title[:50])
            mark = "✓" if c["status"] == "verified" else "✗"
            out.append(f"| {mark} | {_cell(f['text'])} | {src} | {f['label']} | {f['confidence']:.2f} | "
                       f"{len(c['attempts']) - 1} |")
        unverified = [c for c in record["claims"] if c["status"] == "unverified"]
        if unverified:
            out += ["", "## Unverified claims (not used in the review)", ""]
            for c in unverified:
                f = c["final"]
                out.append(f"- {f['text']} — *{papers[f['paper_id']].title}* ({f['label']}, {f['confidence']:.2f})")
    if record["evidence_gaps"]:
        out += ["", "## Evidence gaps", "", *[f"- {g}" for g in record["evidence_gaps"]]]
    if s["invalid_citations_in_review"]:
        out += ["", f"> Warning: the review cites reference numbers that do not exist: {s['invalid_citations_in_review']}"]
    return "\n".join(out) + "\n"
