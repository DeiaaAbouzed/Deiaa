"""Reviewer and editor comments: split them into points, recognise the statistical ones, and draft a polite,
specific, point-by-point reply that says exactly what was changed and quotes the revised text."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .recheck import fmt

TOPICS = [   # key, label, pattern
    ("multiple_t", "Repeated t-tests", r"multiple t[- ]?tests?|t[- ]?tests?.{0,60}(?:more than two|several|multiple|three|four|five) groups|instead of anova|groups?.{0,50}t[- ]?tests?"),
    ("posthoc", "Post hoc test", r"post[- ]?hoc|multiple comparisons?|tukey|bonferroni|dunnett|duncan|\blsd\b|newman|keuls|scheff|family[- ]?wise"),
    ("sd_sem", "SD or SEM", r"\bs\.?e\.?m\b|standard error|\bs\.?d\b|standard deviation|dispersion|error bars?|variability"),
    ("normality", "Normality / test choice", r"normal(?:ity|ly)|gaussian|shapiro|kolmogorov|non[- ]?parametric|parametric|skew|distribution of"),
    ("variance", "Equal variances", r"homogeneity|equal variances?|levene|heteroscedastic|unequal variances?|welch"),
    ("sample_size", "Sample size / power", r"sample size|power (?:analysis|calculation)|number of (?:animals|rats|mice|samples)|small n|\bn\s*=|underpowered|justif"),
    ("software", "Software", r"software|spss|prism|graphpad|\bstata\b|\bsas\b|minitab|statistical program"),
    ("exact_p", "p values", r"exact p|p[- ]?values?|p\s*=\s*0?\.000|significance level|alpha"),
    ("effect", "Effect size / CI", r"effect sizes?|confidence intervals?|\bCIs?\b|magnitude|fold change"),
    ("two_way", "Two-way design", r"two[- ]way|interaction|factorial"),
    ("repeated", "Repeated measures", r"repeated|time[- ]course|longitudinal|over time|same animals"),
    ("outliers", "Outliers / exclusions", r"outliers?|exclu(?:ded|sion)|drop[- ]?outs?|missing data|attrition"),
    ("legend", "n and tests in legends", r"legends?|captions?|figure \d|table \d|each figure|n in each"),
    ("randomization", "Randomisation / blinding", r"randomi[sz]|blind(?:ed|ing)?|allocation"),
    ("correlation", "Correlation / regression", r"correlat|regression"),
    ("general", "Statistical analysis (general)", r"statistic|analys[ie]s|significan|anova|t[- ]?test"),
]
OPENERS = ["We thank the reviewer for this helpful comment.", "We agree with the reviewer, and thank them for pointing this out.",
           "Thank you for raising this point.", "We appreciate this careful observation.",
           "We are grateful to the reviewer for this suggestion.", "The reviewer is right, and we have corrected this."]

HEAD = re.compile(r"^\s*(?:reviewer|referee|editor|associate editor|academic editor)\s*#?\s*(\d+)?\s*[:.)-]?\s*(?:comments?)?\s*[:.]?\s*$", re.I)
START = re.compile(r"^\s*(?:\(?\d{1,2}[.)]|[-•*▪●]\s|(?:comment|point|query|q|remark|issue)\s*#?\s*\d+\s*[:.)-]?|\(?[a-h]\)\s)", re.I)


@dataclass
class Point:
    reviewer: str
    text: str
    topics: list = field(default_factory=list)
    response: str = ""
    changes: str = ""

    @property
    def statistical(self):
        return bool(self.topics)


def split_points(text: str) -> list:
    lines = [l.rstrip() for l in (text or "").replace("\r", "").split("\n")]
    numbered = sum(1 for l in lines if START.match(l)) >= 2
    pts, cur, who = [], [], ""
    def flush():
        t = " ".join(x.strip() for x in cur if x.strip()).strip()
        if len(t) > 8:
            pts.append(Point(who, re.sub(r"^\s*(?:\(?\d{1,2}[.)]|[-•*▪●]|(?:comment|point|query|q|remark|issue)\s*#?\s*\d+\s*[:.)-]?)\s*", "", t, flags=re.I)))
        cur.clear()
    for l in lines:
        h = HEAD.match(l)
        if h:
            flush(); who = l.strip().rstrip(":"); continue
        if not l.strip():
            if not numbered:
                flush()
            continue
        if numbered and START.match(l):
            flush()
        cur.append(l)
    flush()
    return pts


def classify(text: str) -> list:
    low = text.lower()
    found = [k for k, _, pat in TOPICS if re.search(pat, low, re.I)]
    if "multiple_t" in found and "posthoc" in found:
        found.remove("posthoc")
    if len(found) > 1 and "general" in found:
        found.remove("general")
    return found


def _quote(methods, *keys):
    """The sentences of the corrected Statistical analysis section that answer the point."""
    sents = re.split(r"(?<=\.)\s+(?=[A-Z\[])", methods)
    pick = [s for s in sents if any(re.search(k, s, re.I) for k in keys)]
    return " ".join(pick[:3])


def respond(points, ctx) -> list:
    """ctx: plan (writer.Plan), methods (str), legend (str), rechecks, issues, raw_done (bool)."""
    P, M = ctx["plan"], ctx["methods"]
    rechecks, raw_done = ctx.get("rechecks", []), ctx.get("raw_done", False)
    mism = [r for r in rechecks if r.mismatches]
    told = False
    k = 0
    for pt in points:
        pt.topics = classify(pt.text)
        if not pt.topics:
            pt.response = ("[Response by the authors: this comment is not about the statistics. Thank the reviewer, say what "
                           "was changed, and give the page and line numbers.]")
            continue
        parts, quote = [OPENERS[k % len(OPENERS)]], []
        k += 1
        for t in pt.topics:
            if t == "multiple_t":
                parts.append("Because more than two groups were compared, the repeated t-tests have been replaced by one-way "
                             "ANOVA followed by a post hoc test, which keeps the family-wise error rate at 5%.")
                quote.append(_quote(M, r"ANOVA", r"Kruskal"))
            elif t == "posthoc":
                parts.append(f"All pairwise comparisons are now made with {_ph(P)}, which controls the family-wise error "
                             f"rate, and the test is named in the Methods and in every figure legend.")
                quote.append(_quote(M, r"followed by", r"Games"))
            elif t == "sd_sem":
                parts.append("The data are now presented as mean ± SD, which describes the variability between animals; the "
                             "SDs in the tables were recalculated from the SEM and n (SD = SEM × √n), and the error bars in "
                             "the figures now show the SD." if P.dispersion == "SD" else
                             "We have stated explicitly that the values are mean ± SEM, together with n per group, so that the "
                             "SD can be derived (SD = SEM × √n).")
                quote.append(_quote(M, r"presented as"))
            elif t == "normality":
                parts.append("The normality of the residuals was checked with the Shapiro-Wilk test and Q-Q plots"
                             + ("; variables that were not normally distributed were analysed with non-parametric tests and are "
                                "shown as median (IQR)." if P.nonparam else
                                ", and the assumption was met for the variables analysed with parametric tests.")
                             + ("" if raw_done else " [Authors: confirm with the raw data.]"))
                quote.append(_quote(M, r"Shapiro", r"Kruskal|Mann"))
            elif t == "variance":
                parts.append("Homogeneity of variances was tested with the Brown-Forsythe test, and Welch's ANOVA with the "
                             "Games-Howell test was used where variances were unequal.")
                quote.append(_quote(M, r"Brown", r"Welch"))
            elif t == "sample_size":
                parts.append((f"Each group included {P.n} {P.unit}. " if P.n else "")
                             + ("The sample size was based on a power analysis, as now described in the Methods."
                                if P.power else "We have added how the sample size was determined [authors: power analysis "
                                "(effect size, α = 0.05, power = 0.80) or the resource equation], and we acknowledge the "
                                "modest group size as a limitation in the Discussion."))
                quote.append(_quote(M, r"sample size", r"per group"))
            elif t == "software":
                parts.append("The statistical software, its version and vendor are now given in the Statistical analysis "
                             "section.")
                quote.append(_quote(M, r"performed with"))
            elif t == "exact_p":
                parts.append("Exact p values are now reported (p < 0.001 below that level) together with the test statistic, "
                             "and 'p = 0.000' has been corrected throughout.")
                quote.append(_quote(M, r"exact p"))
            elif t == "effect":
                parts.append("For the main comparisons we now report the mean difference with its 95% confidence interval in "
                             "addition to the p value.")
                quote.append(_quote(M, r"confidence interval"))
            elif t == "two_way":
                parts.append("We agree that the design has two factors; the data were re-analysed by two-way ANOVA, and the "
                             "interaction is reported first. [Authors: give F and p for the interaction.]")
            elif t == "repeated":
                parts.append("Measurements taken repeatedly in the same animals are now analysed by repeated-measures ANOVA "
                             "(Greenhouse-Geisser correction) instead of separate comparisons at each time point.")
            elif t == "outliers":
                parts.append("No data were excluded [authors: or state how many animals or values were excluded and why, and "
                             "whether the criteria were set before the analysis]; the number analysed per group is given in each "
                             "legend.")
            elif t == "legend":
                parts.append("Every figure legend and table footnote now states the dispersion measure, n per group, the test "
                             "and the post hoc test, and the meaning of each symbol.")
                quote.append(ctx.get("legend", ""))
            elif t == "randomization":
                parts.append("[Authors: describe how animals were randomly allocated to groups and whether the outcome "
                             "assessment was blinded (ARRIVE 2.0 items 4 and 5).]")
            elif t == "correlation":
                parts.append(f"Correlations are now reported as {P.correlation or 'Pearson'}'s r with its 95% confidence "
                             "interval and the number of pairs.")
            elif t == "general":
                parts.append("The statistical analysis has been revised and is now described in full, so that it can be "
                             "reproduced: the tests, the post hoc procedure, the checks of the assumptions, the significance "
                             "level and the software.")
                quote.append(_quote(M, r"ANOVA|t-test", r"performed with"))
        if mism and not told and any(t in pt.topics for t in ("general", "posthoc", "multiple_t")):
            told = True
            names = ", ".join(r.marker for r in mism[:4])
            parts.append(f"While re-checking the analysis we also corrected the significance symbols for {names}, so that "
                         "they match the reported means, SDs and group sizes.")
        pt.response = " ".join(dict.fromkeys(parts))
        q = " ".join(dict.fromkeys(x for x in quote if x))
        pt.changes = (f"Revised text (Statistical analysis, page [x], lines [x–x]): \"{q}\"" if q else
                      "Changes: page [x], lines [x–x].")
    return points


def _ph(P):
    return {"Tukey": "Tukey's multiple comparisons test", "Dunnett": "Dunnett's test versus the control group",
            "Bonferroni": "Bonferroni-corrected comparisons", "Šidák": "Šidák's multiple comparisons test"}.get(P.posthoc, P.posthoc)
