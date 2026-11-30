"""Optional: Claude polishes the reply to the reviewers and the Statistical analysis section, using only the facts the
app found. Numbers it adds that are not in those facts are flagged [check: …], as in the paper writer."""
from __future__ import annotations

import json

from ..report import ai_writer as AW

SYSTEM = """You are a senior biostatistician and pharmacology/toxicology author helping colleagues revise a manuscript \
after peer review. You receive the reviewers' comments, the problems found in the statistics, the re-check of the \
reported tables, a draft corrected Statistical analysis section and draft replies.

Rules:
1. Use only facts in the data you are given. Do not invent results, p values, sample sizes, software versions, or \
analyses the authors did not do. Where the authors must supply a fact, keep or write a short bracketed prompt such as \
[give the version of GraphPad Prism].
2. Keep every statement in the draft Statistical analysis section that is true for the analysis described; improve its \
order and wording so it reads like a well-written Methods subsection (about 120-220 words, past tense, no lists).
3. Replies: one per comment, in the same order. Courteous but not servile, specific, in the first person plural. Say \
what was changed and where ("Statistical analysis, page [x], lines [x-x]"). If the reviewer is right, say so plainly. \
If a request cannot be met (for example raw data not available), explain why politely and say what was done instead. \
For comments that are not about statistics, write a short bracketed prompt for the authors instead of a reply.
4. Avoid machine-like phrasing: no "delve", "crucial", "pivotal", "notably", "furthermore" chains, no em dashes.
Return only the JSON required."""

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["methods", "replies"],
          "properties": {"methods": {"type": "string"},
                         "replies": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                                "required": ["reply", "changes"],
                                                                "properties": {"reply": {"type": "string"},
                                                                               "changes": {"type": "string"}}}}}}


def context(review) -> dict:
    return {"manuscript": review.doc.name,
            "found_in_manuscript": {"software": [list(s) for s in review.facts.software], "tests": review.facts.tests,
                                    "post_hoc": review.facts.posthoc, "dispersion": review.facts.dispersion,
                                    "n_per_group": review.facts.n_group, "alpha": review.facts.alpha,
                                    "original_statistics_section": review.facts.section_text},
            "problems": [{"severity": i.severity, "problem": i.title, "evidence": i.evidence, "fix": i.fix} for i in review.issues],
            "table_recheck": [{"marker": r.marker, "test": r.test, "statistic": r.stat, "p": r.p, "post_hoc": r.posthoc,
                               "mismatches": [list(m) for m in r.mismatches]} for r in review.rechecks],
            "raw_data_reanalysed": review.raw_done,
            "draft_methods": review.methods,
            "figure_legend": review.legend, "table_footnote": review.footnote,
            "comments": [{"reviewer": p.reviewer, "comment": p.text, "draft_reply": p.response, "draft_changes": p.changes}
                         for p in review.points]}


def polish(review, key, model=AW.DEFAULT_MODEL, client=None):
    ctx = context(review)
    user = ("Revise the draft Statistical analysis section and write the replies.\n\n<review_data>\n"
            + json.dumps(ctx, ensure_ascii=False, indent=1, default=str) + "\n</review_data>")
    out = AW.call_claude(ctx, key, model, "high", client, system=SYSTEM, schema=SCHEMA, user=user)
    allowed = AW.allowed_numbers(ctx)
    flagged = []
    m, bad = AW.check_numbers(out.get("methods", ""), allowed); flagged += bad
    if m.strip():
        review.methods = m
    for p, r in zip(review.points, out.get("replies", [])):
        t, bad = AW.check_numbers(r.get("reply", ""), allowed); flagged += bad
        c, bad2 = AW.check_numbers(r.get("changes", ""), allowed); flagged += bad2
        if t.strip():
            p.response, p.changes = t, c
    review.ai_model = model
    review.ai_flagged = flagged
    return review
