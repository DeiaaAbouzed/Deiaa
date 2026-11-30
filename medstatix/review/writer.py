"""The corrected Statistical analysis section, the figure legend and table footnote statements, and the software
statement, written from what the manuscript reports and what the re-check found."""
from __future__ import annotations

from dataclasses import dataclass, field

from ..core.result import APP_NAME, APP_VERSION

GOOD_POSTHOC = ("Tukey", "Dunnett", "Bonferroni", "Šidák", "Games-Howell", "Dunn", "Holm")
POSTHOC_FULL = {"Tukey": "Tukey's multiple comparisons test", "Dunnett": "Dunnett's multiple comparisons test",
                "Bonferroni": "the Bonferroni correction", "Šidák": "Šidák's multiple comparisons test",
                "Games-Howell": "the Games-Howell test", "Dunn": "Dunn's test with Holm correction",
                "Holm": "the Holm correction"}


@dataclass
class Plan:
    """What the corrected text will say. Filled by plan_from(); every field can be changed in the window."""
    software: list = field(default_factory=list)     # [(name, version, vendor)]
    medstatix: bool = True                           # mention that the analysis was re-run/checked in MedStatix Pro
    dispersion: str = "SD"
    n: int = 0
    unit: str = "animals"
    k: int = 0
    paired: bool = False
    two_way: bool = False
    posthoc: str = "Tukey"
    vs_control_only: bool = False
    nonparam: bool = False                           # some markers analysed non-parametrically
    welch: bool = False                              # some markers needed Welch's ANOVA
    correlation: str = ""                            # "Pearson" | "Spearman" | ""
    categorical: bool = False
    alpha: str = "0.05"
    power: bool = False
    control: str = "the control group"
    model: str = ""
    to_confirm: list = field(default_factory=list)   # statements the authors must confirm


def plan_from(F, rechecks, raw=None, unit="animals") -> Plan:
    P = Plan(unit=unit)
    P.software = [s for s in F.software if s[0] != "MedStatix Pro"]
    P.dispersion = "SEM" if F.dispersion == "SEM" else "SD"
    P.n = F.n_group or (max(max(r.n.values()) for r in rechecks) if rechecks else 0)
    P.k = max([len(r.groups) for r in rechecks] or [0])
    P.paired = "paired t-test" in F.tests or "repeated-measures ANOVA" in F.tests
    P.two_way = "two-way ANOVA" in F.tests
    ph = [p for p in F.posthoc if p in GOOD_POSTHOC and p not in ("Holm", "Dunn", "Games-Howell")]
    P.posthoc = ph[0] if ph else "Tukey"
    P.vs_control_only = P.posthoc == "Dunnett"
    P.nonparam = any(t in F.tests for t in ("Kruskal-Wallis test", "Mann-Whitney U test"))
    P.welch = any(r.test.startswith("Welch") for r in rechecks)
    P.correlation = "Spearman" if "Spearman correlation" in F.tests else "Pearson" if "Pearson correlation" in F.tests else ""
    P.categorical = any(t in F.tests for t in ("chi-square test", "Fisher's exact test"))
    P.alpha = F.alpha or "0.05"
    if P.alpha.startswith("."):
        P.alpha = "0" + P.alpha
    P.power = F.power
    if rechecks:
        P.control = rechecks[0].control or P.control
        P.model = next((r.model for r in rechecks if r.model), "")
    if raw is not None:                    # the analysis was re-run on the raw data: describe exactly what was used
        tests = set(raw.get("tests", []))
        P.welch = "Welch's ANOVA" in tests
        P.nonparam = "Kruskal-Wallis" in tests
        P.posthoc = "Tukey"; P.vs_control_only = False
        P.n = raw.get("n") or P.n
        P.k = raw.get("k") or P.k
        P.control = raw.get("control") or P.control
        P.model = raw.get("model", P.model)
        P.dispersion = "SD"
    return P


def _sw_phrase(sw):
    name, ver, vendor = sw
    v = f" version {ver}" if ver else " [version]"
    return f"{name}{v}" + (f" ({vendor})" if vendor else "")


def methods_text(P: Plan, raw_done=False) -> str:
    S = []
    eb = "standard deviation (SD" if P.dispersion == "SD" else "standard error of the mean (SEM"
    n = f"n = {P.n} {P.unit} per group" if P.n else "n = [number] per group"
    S.append(f"Data are presented as mean ± {eb}; {n})" + (", or as median (interquartile range) for variables that "
                                                         "were not normally distributed" if P.nonparam else "") + ".")
    S.append("The normality of the residuals was assessed with the Shapiro-Wilk test and Q-Q plots, and the homogeneity "
             "of variances with the Brown-Forsythe test.")
    if P.two_way:
        S.append(f"Data were analysed by two-way analysis of variance (ANOVA), with the interaction term tested first, "
                 f"followed by {POSTHOC_FULL.get(P.posthoc, P.posthoc)}.")
    elif P.k >= 3 or not P.k:
        if P.paired:
            S.append("Repeated measurements were analysed by repeated-measures ANOVA with the Greenhouse-Geisser correction, "
                     f"followed by {POSTHOC_FULL.get(P.posthoc, P.posthoc)}.")
        else:
            versus = (f" to compare each treated group with {P.control}" if P.vs_control_only else
                      " for all pairwise comparisons")
            S.append(f"Differences among groups were analysed by one-way analysis of variance (ANOVA) followed by "
                     f"{POSTHOC_FULL.get(P.posthoc, P.posthoc)}{versus}.")
        if P.welch:
            S.append("When variances were unequal, Welch's ANOVA followed by the Games-Howell test was used.")
        if P.nonparam:
            S.append("Variables that were not normally distributed were analysed by the Kruskal-Wallis test followed by "
                     "Dunn's test with Holm correction.")
    else:
        S.append(("Paired comparisons were made with the paired t-test" if P.paired else
                  "The two groups were compared with the unpaired Student's t-test, or with Welch's t-test when variances "
                  "were unequal") + (", and with the Mann-Whitney U test for variables that were not normally distributed"
                                      if P.nonparam else "") + ".")
    if P.correlation:
        S.append(f"Associations between variables were assessed with {P.correlation}'s correlation coefficient (r) with "
                 f"its 95% confidence interval.")
    if P.categorical:
        S.append("Categorical variables were compared with the chi-square test, or Fisher's exact test when an expected "
                 "count was below 5.")
    S.append("Results are reported with the test statistic, exact p values (p < 0.001 below that level) and, for the main "
             "comparisons, the mean difference with its 95% confidence interval.")
    if not P.power:
        S.append("[The sample size was determined by … (power analysis: effect size, α = 0.05, power = 0.80; or the "
                 "resource equation).]")
    S.append(f"All tests were two-sided, and p < {P.alpha} was considered statistically significant.")
    S.append(software_statement(P, raw_done))
    return " ".join(S)


def software_statement(P: Plan, raw_done=False) -> str:
    sw = list(P.software)
    if sw:
        s = "Statistical analyses were performed with " + _join([_sw_phrase(x) for x in sw])
        if P.medstatix:
            s += (f", and the analyses were re-run with {APP_NAME} version {APP_VERSION}" if raw_done else
                  f", and the reported results were checked with {APP_NAME} version {APP_VERSION}")
        return s + "."
    if P.medstatix:
        return f"Statistical analyses were performed with {APP_NAME} version {APP_VERSION}."
    return "Statistical analyses were performed with [software, version (vendor, city, country)]."


def _join(xs):
    xs = [x for x in xs if x]
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def _symbols(sym, who):
    return (f"{sym}p < 0.05, {sym * 2}p < 0.01, {sym * 3}p < 0.001 versus {who}")


def legend_text(P: Plan, kind="figure") -> str:
    eb = "SD" if P.dispersion == "SD" else "SEM"
    n = f"n = {P.n} per group" if P.n else "n = [number] per group"
    if kind == "figure":
        s = f"Bars show the mean ± {eb} with individual values ({n})."
    else:
        s = f"Values are mean ± {eb} ({n})."
    if P.k >= 3 or not P.k:
        s += f" One-way ANOVA followed by {POSTHOC_FULL.get(P.posthoc, P.posthoc)}"
        if P.welch:
            s += " (Welch's ANOVA with the Games-Howell test where variances were unequal)"
        s += "."
    else:
        s += " Unpaired Student's t-test."
    s += " " + _symbols("*", P.control) + (f"; {_symbols('#', P.model)}" if P.model else "") + "."
    return s


def captions(P: Plan) -> dict:
    return {"figure": legend_text(P, "figure"), "table": legend_text(P, "table"),
            "software": software_statement(P), "methods": methods_text(P)}


def to_confirm(P: Plan, raw_done: bool) -> list:
    """Statements in the corrected text that the app could not verify from what it was given."""
    out = []
    if not raw_done:
        out.append("The normality (Shapiro-Wilk) and equal-variance (Brown-Forsythe) checks need the raw data: load them "
                   "in MedStatix Pro (or give the raw data file here) and keep the sentence only if you ran them.")
        out.append("If you keep a test other than the one written here, change the sentence to match the test you used.")
    if not P.n:
        out.append("Write the number of animals per group.")
    if any(not v for _, v, _ in P.software):
        out.append("Write the version of each software.")
    if not P.power:
        out.append("Complete or delete the sentence in [brackets] on how the sample size was chosen.")
    return out
