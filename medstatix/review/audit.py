"""The statistical problems that reviewers raise most often, checked against what the manuscript says.

Each finding carries its severity, the evidence found in the text, why it matters and the fix, in English (for the
report and the reply to reviewers) and Arabic (for the app)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .recheck import fmt


@dataclass
class Issue:
    key: str
    severity: str                # major | minor | info
    title: str
    title_ar: str
    why: str
    fix: str
    evidence: str = ""
    where: list = field(default_factory=list)     # paragraph indices (Word comments are anchored there)
    fixed: bool = False                           # corrected automatically in the revised text


SEV_ORDER = {"major": 0, "minor": 1, "info": 2}


def run(doc, F, rechecks, k_groups: int = 0) -> list:
    I = []
    sec = F.section
    secw = sec[:1] or ([F.section_head] if F.section_head >= 0 else [])
    para = lambda pat: [i for i, p in enumerate(doc.paragraphs) if re.search(pat, p or "", re.I)][:6]
    parametric = any(t in F.tests for t in ("Student's t-test", "one-way ANOVA", "two-way ANOVA", "Welch's ANOVA",
                                             "repeated-measures ANOVA", "paired t-test", "Welch's t-test"))
    k = k_groups or max([len(r.groups) for r in rechecks] or [0])

    if not sec:
        I.append(Issue("no_section", "major", "No Statistical analysis section", "لا يوجد قسم للتحليل الإحصائي",
                       "Journals require a separate subsection that names the tests, the software, the dispersion measure, "
                       "n and the significance level, so that the analysis can be reproduced.",
                       "Add a 'Statistical analysis' subsection at the end of the Methods (the corrected text is given below).",
                       fixed=True))
    if not F.software:
        I.append(Issue("no_software", "major", "Statistical software not named", "لم يُذكر البرنامج الإحصائي",
                       "The software and its version must be reported (ARRIVE 2.0 item 7, most journals' author "
                       "instructions).", "Name the software, version and vendor.", where=secw, fixed=True))
    else:
        nov = [s[0] for s in F.software if not s[1] and s[0] not in ("Microsoft Excel", "MedStatix Pro")]
        if nov:
            I.append(Issue("no_version", "minor", "Software version missing", "رقم إصدار البرنامج غير مذكور",
                           "Results can differ between versions; journals ask for the exact version.",
                           f"Add the version of {', '.join(nov)} (e.g. 'GraphPad Prism version 10.2').", ", ".join(nov),
                           where=secw, fixed=True))
        if any(s[0] == "Microsoft Excel" for s in F.software) and len(F.software) == 1:
            I.append(Issue("excel_only", "minor", "Excel used as the statistics software", "استخدام Excel كبرنامج إحصائي",
                           "Excel has no proper post hoc tests or assumption checks, and reviewers often question it.",
                           "Re-run the analysis in dedicated software (MedStatix Pro, Prism, SPSS or R) and cite it.",
                           where=secw))
    if not F.dispersion:
        I.append(Issue("no_dispersion", "major", "Dispersion measure not stated", "لم يُذكر مقياس التشتت (SD أو SEM)",
                       "Readers cannot interpret 'mean ± x' without knowing whether x is the SD or the SEM.",
                       "State 'Data are presented as mean ± SD (n = … per group)'.", where=secw, fixed=True))
    elif F.dispersion in ("SEM", "both"):
        I.append(Issue("sem", "minor", "SEM used to describe the data", "استخدام SEM لوصف البيانات",
                       "SEM describes the precision of the mean, not the variability of the animals; it looks smaller than "
                       "the SD and many journals (e.g. BJP, JPET, Elsevier toxicology journals) now ask for SD."
                       + (" The text uses both SD and SEM, which is inconsistent." if F.dispersion == "both" else ""),
                       "Report mean ± SD (SD = SEM × √n); the corrected table values can be calculated from the SEM and n.",
                       where=para(r"S\.?E\.?M|standard error")))
    if not F.n_group:
        I.append(Issue("no_n", "major", "Sample size per group not stated", "لم يُذكر عدد العينة في كل مجموعة",
                       "n per group is needed in the Methods, every table and every figure legend.",
                       "Write n per group (e.g. 'n = 6 rats per group') in the Methods and legends.", where=secw))
    if not F.power:
        I.append(Issue("no_power", "minor", "No sample-size justification", "لا يوجد تبرير لحجم العينة",
                       "ARRIVE 2.0 (item 2b) asks how the sample size was decided (power analysis or the resource equation).",
                       "Add one sentence on how n was chosen; MedStatix Pro → Sample size gives the calculation.",
                       where=secw))
    if parametric and not F.normality:
        I.append(Issue("no_normality", "minor", "Normality not checked", "لم يُذكر اختبار التوزيع الطبيعي",
                       "ANOVA and t-tests assume normally distributed residuals; reviewers ask how this was checked.",
                       "State that normality was checked with the Shapiro-Wilk test (and Q-Q plots).", where=secw, fixed=True))
    if parametric and not F.variance and k >= 2:
        I.append(Issue("no_variance", "minor", "Equality of variances not checked", "لم يُذكر اختبار تجانس التباين",
                       "Tukey's test and Student's t-test assume equal variances.",
                       "State that homogeneity of variance was checked (Levene or Brown-Forsythe test) and that Welch's "
                       "ANOVA with Games-Howell was used where it failed.", where=secw, fixed=True))
    if "Student's t-test" in F.tests and k >= 3 and not any(t.endswith("ANOVA") or t.startswith("Kruskal") for t in F.tests):
        I.append(Issue("multiple_t", "major", "Several groups compared with repeated t-tests",
                       "مقارنة أكثر من مجموعتين باختبارات t متكررة",
                       f"With {k} groups, repeated t-tests inflate the chance of a false positive "
                       f"(about {100 * (1 - 0.95 ** (k * (k - 1) // 2)):.0f} % for all pairs).",
                       "Use one-way ANOVA with a post hoc test (or Kruskal-Wallis with Dunn's test).",
                       where=para(r"t[- ]?test"), fixed=True))
    elif "Student's t-test" in F.tests and k >= 3:
        I.append(Issue("t_with_anova", "minor", "t-tests named together with ANOVA", "ذكر اختبار t مع ANOVA",
                       "With three or more groups, pairwise t-tests after (or instead of) ANOVA do not correct for multiple "
                       "comparisons; reviewers ask which test produced each p value.",
                       "Use the post hoc test for all pairwise comparisons and keep the t-test only for two-group comparisons.",
                       where=para(r"t[- ]?test"), fixed=True))
    anovas = [t for t in F.tests if "ANOVA" in t]
    if anovas and not [p for p in F.posthoc if p not in ("Holm", "Benjamini-Hochberg")]:
        I.append(Issue("no_posthoc", "major", "ANOVA without a named post hoc test", "ANOVA بدون اختبار بعدي مُسمّى",
                       "An ANOVA p value says only that some groups differ; the pairwise symbols in the tables need a post "
                       "hoc test.", "Name the post hoc test (Tukey for all pairs, Dunnett versus control).", where=secw,
                       fixed=True))
    weak = [p for p in F.posthoc if p in ("Newman-Keuls", "Fisher's LSD", "Duncan")]
    if weak:
        I.append(Issue("weak_posthoc", "minor", f"{', '.join(weak)} post hoc test", "اختبار بعدي لا يضبط الخطأ الكلي",
                       f"{', '.join(weak)} does not control the family-wise error rate and many reviewers no longer accept it.",
                       "Use Tukey's test (all pairs) or Dunnett's test (versus control); the re-check below uses Tukey-Kramer.",
                       ", ".join(weak), where=para("|".join({"Newman-Keuls": r"newman", "Fisher's LSD": r"\bLSD\b",
                                                             "Duncan": r"duncan"}[w] for w in weak)), fixed=True))
    if "two-way ANOVA" not in F.tests and re.search(r"\b(?:sex|gender|time points?|weeks?|days?)\b.*\b(?:and|×|x)\b.*\btreatment", doc.text, re.I):
        I.append(Issue("factorial", "info", "Possible two-factor design", "قد يكون التصميم بعاملين",
                       "If the groups combine two factors (e.g. treatment × time, or treatment × sex), two-way ANOVA tests "
                       "the interaction that one-way ANOVA cannot.", "Consider two-way ANOVA (MedStatix Pro → Two-way ANOVA)."))
    if F.p000:
        I.append(Issue("p000", "minor", "p = 0.000 written", "كتابة p = 0.000",
                       "A p value is never zero; software prints 0.000 when p < 0.0005.",
                       "Write 'p < 0.001'.", ", ".join(sorted({t for _, t in F.p000})), where=[i for i, _ in F.p000][:10],
                       fixed=True))
    if F.p_thresh > 0 and F.p_exact <= 0:
        I.append(Issue("no_exact_p", "minor", "Only p thresholds reported", "ذُكرت حدود p فقط دون القيم الدقيقة",
                       "Journals following APA/ICMJE ask for exact p values (p = 0.012) except below 0.001.",
                       "Report exact p values for the main comparisons and the test statistic (F, t, H).",
                       where=para(r"\bp\s*[<>]")[:3]))
    if not F.alpha:
        I.append(Issue("no_alpha", "minor", "Significance level not stated", "لم يُذكر مستوى الدلالة",
                       "The threshold (and whether tests were two-sided) should be stated.",
                       "Add 'p < 0.05 (two-sided) was considered statistically significant'.", where=secw, fixed=True))
    if not F.effect:
        I.append(Issue("no_effect", "info", "No effect sizes or confidence intervals", "لا توجد أحجام أثر أو فترات ثقة",
                       "Several journals now ask for the size of the difference (mean difference with 95% CI), not only p.",
                       "Give the mean difference with its 95% CI for the main comparisons (MedStatix Pro reports them)."))
    for R in rechecks:
        if R.notes and any("SD of zero" in n for n in R.notes):
            I.append(Issue("sd_zero", "major", f"{R.marker}: SD of zero", f"{R.marker}: انحراف معياري صفر",
                           R.notes[0], "Check the raw data for this marker."))
        if R.mismatches:
            lines = "; ".join(f"{g} vs {v}: reported {rep}, recomputed p = {fmt(p)}" for g, v, rep, p in R.mismatches)
            I.append(Issue("mismatch", "major", f"{R.marker}: significance symbols do not match the numbers",
                           f"{R.marker}: رموز الدلالة لا تطابق الأرقام",
                           f"Recomputed from the reported means, SDs and n ({R.test} with {R.posthoc or 'no post hoc'}).",
                           "Check the analysis of this marker; the corrected symbols are given in the re-check table. If the "
                           "authors used a different test (e.g. Dunnett or a non-parametric test), state it in the legend.",
                           lines))
        if R.test.startswith("Welch") and any(t in F.tests for t in ("one-way ANOVA", "Student's t-test")) and \
                not any(t.startswith("Welch") for t in F.tests):
            I.append(Issue("hetero", "minor", f"{R.marker}: unequal variances",
                           f"{R.marker}: تباين غير متجانس بين المجموعات",
                           f"The largest SD is {R.sd_ratio:.1f}× the smallest"
                           + (f" (Bartlett p = {fmt(R.bartlett_p)})" if R.bartlett_p == R.bartlett_p else "")
                           + "; Tukey's test and Student's t-test assume equal variances.",
                           "Use Welch's ANOVA with Games-Howell (or a log transformation) for this marker."))
        skew = [n for n in R.notes if "skewed" in n]
        if skew:
            I.append(Issue("skew", "info", f"{R.marker}: probably skewed", f"{R.marker}: البيانات غالبًا ملتوية",
                           skew[0], "Consider median (IQR) and Kruskal-Wallis with Dunn's test for this marker."))
    I.sort(key=lambda x: SEV_ORDER[x.severity])
    return I
