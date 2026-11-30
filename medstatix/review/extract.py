"""Find what a manuscript says about its statistics: the software, the tests, the dispersion measure, n per group,
the significance level, how p values are written, where the Statistical analysis section is, and the tables of
mean ± SD (or SEM) with their significance symbols."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# name, regex, vendor statement (for the corrected text)
SOFTWARE = [
    ("GraphPad Prism", r"graph\s*pad|prism", "GraphPad Software, Boston, MA, USA"),
    ("IBM SPSS Statistics", r"\bspss\b", "IBM Corp., Armonk, NY, USA"),
    ("SAS", r"\bSAS\b", "SAS Institute Inc., Cary, NC, USA"),
    ("Stata", r"\bstata\b", "StataCorp LLC, College Station, TX, USA"),
    ("R", r"\bR\s+(?:software|version|statistical|project|\(version|\d)|\bR\s*\(R Core|R Foundation", "R Foundation for Statistical Computing, Vienna, Austria"),
    ("Minitab", r"\bminitab\b", "Minitab LLC, State College, PA, USA"),
    ("Microsoft Excel", r"\bexcel\b", "Microsoft Corp., Redmond, WA, USA"),
    ("JMP", r"\bJMP\b", "SAS Institute Inc., Cary, NC, USA"),
    ("Statistica", r"\bstatistica\b", "TIBCO Software Inc., Palo Alto, CA, USA"),
    ("jamovi", r"\bjamovi\b", "The jamovi project, Sydney, Australia"),
    ("JASP", r"\bJASP\b", "JASP Team, University of Amsterdam, the Netherlands"),
    ("MedCalc", r"\bmedcalc\b", "MedCalc Software Ltd, Ostend, Belgium"),
    ("SigmaPlot", r"\bsigma\s*plot\b|\bsigmastat\b", "Systat Software Inc., San Jose, CA, USA"),
    ("OriginPro", r"\borigin(?:pro)?\b\s*(?:\d|pro|software|lab)", "OriginLab Corp., Northampton, MA, USA"),
    ("Python (SciPy)", r"\bscipy\b|\bpython\b", "Python Software Foundation"),
    ("MedStatix Pro", r"medstatix", ""),
]

TESTS = {   # canonical name → pattern
    "Student's t-test": r"(?:student'?s?\s*)?(?:unpaired\s+|independent[- ]samples?\s+|two[- ]sample\s+)?t[- ]?test",
    "paired t-test": r"paired\s+(?:student'?s?\s*)?t[- ]?test",
    "Welch's t-test": r"welch'?s?\s*(?:corrected\s*)?t[- ]?test",
    "one-way ANOVA": r"one[- ]way\s+(?:analysis\s+of\s+variance|anova)|\banova\b(?!.*two[- ]way)",
    "two-way ANOVA": r"two[- ]way\s+(?:analysis\s+of\s+variance|anova)",
    "repeated-measures ANOVA": r"repeated[- ]measures?\s+(?:analysis\s+of\s+variance|anova)",
    "Welch's ANOVA": r"welch'?s?\s+anova",
    "Kruskal-Wallis test": r"kruskal[- –]wallis",
    "Mann-Whitney U test": r"mann[- –]whitney|wilcoxon rank[- ]sum",
    "Wilcoxon signed-rank test": r"wilcoxon(?!\s+rank[- ]sum)",
    "Friedman test": r"\bfriedman\b",
    "chi-square test": r"chi[- ]?squ?are|χ2|χ²",
    "Fisher's exact test": r"fisher'?s?\s+exact",
    "Pearson correlation": r"pearson",
    "Spearman correlation": r"spearman",
    "linear regression": r"linear\s+regression",
    "log-rank test": r"log[- ]rank",
}
POSTHOC = {
    "Tukey": r"tukey", "Bonferroni": r"bonferroni", "Dunnett": r"dunnett", "Newman-Keuls": r"newman[- –]keuls|\bsnk\b",
    "Fisher's LSD": r"\blsd\b|least significant difference|fisher'?s?\s+lsd", "Duncan": r"duncan",
    "Scheffé": r"scheff", "Šidák": r"[sš]id[aá]k", "Games-Howell": r"games[- –]howell", "Dunn": r"\bdunn'?s?\b(?!ett)",
    "Holm": r"\bholm\b", "Benjamini-Hochberg": r"benjamini|false discovery",
}
WEAK_POSTHOC = {"Newman-Keuls", "Fisher's LSD", "Duncan"}
NORMALITY = r"shapiro|kolmogorov|smirnov|d'?agostino|anderson[- ]darling|normality|normally distributed|q[- ]?q plot"
VARIANCE = r"levene|bartlett|brown[- ]forsythe|homogeneity of variance|equal variances?|homoscedastic"
POWER = r"power (?:analysis|calculation)|sample size (?:was )?(?:calculat|determin|estimat|justif)|g\*?power|resource equation"
EFFECT = r"effect size|cohen'?s?\s*d|eta[- ]squared|η2|η²|95\s*%\s*(?:confidence interval|ci)|\bCI\b"
STAT_HEAD = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?(?:statistical analys[ie]s|statistics|statistical methods?|data analys[ie]s|"
                       r"statistical evaluation|biostatistics?|التحليل الإحصائي)\s*[:.]?\s*$", re.I)
INLINE_STAT_HEAD = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?\s*)?(statistical analys[ie]s|statistics|data analys[ie]s)\s*[:.]\s+", re.I)

NUM_WORDS = {"three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12,
             "fifteen": 15, "twenty": 20}
N_RE = [re.compile(r"\bn\s*=\s*(\d{1,3})\b", re.I),
        re.compile(r"\b(\d{1,3}|" + "|".join(NUM_WORDS) + r")\s+(?:rats?|mice|animals?|rabbits?|patients?|subjects?|"
                   r"guinea pigs?|hamsters?|samples?)\s*(?:each|per\s+group|/\s*group|in each group)", re.I),
        re.compile(r"(?:each|per)\s+group\s*\(?\s*n\s*=\s*(\d{1,3})", re.I),
        re.compile(r"(?:groups?\s+of|groups?\s*\(n\s*=?\s*)(\d{1,3}|" + "|".join(NUM_WORDS) + r")\b", re.I)]
P000 = re.compile(r"\b[pP]\s*(?:value\s*)?[=＝]\s*0?\.0{2,4}\b(?!\d*[1-9])")
P_EXACT = re.compile(r"\b[pP]\s*(?:value\s*)?[=＝]\s*0?\.\d+")
P_THRESH = re.compile(r"\b[pP]\s*(?:value\s*)?[<>≤≥]\s*0?\.\d+")
ALPHA = re.compile(r"(?:p|P)\s*(?:value\s*)?(?:<|≤|less than|of less than)\s*(0?\.0[15]|0?\.001)\s*(?:was|were)?\s*"
                   r"(?:considered|regarded|accepted|taken|set|defined)|signific\w*\s+(?:level|threshold)\s*(?:was|of)?\s*"
                   r"(?:set\s+at\s*)?(?:α\s*=\s*|p\s*[<=]\s*)?(0?\.0[15])", re.I)
SEM_RE = re.compile(r"(?:mean\s*)?±\s*(?:the\s+)?(?:s\.?e\.?m\.?\b|standard error)|\bS\.?E\.?M\.?\b|standard error of the mean", re.I)
SD_RE = re.compile(r"±\s*(?:the\s+)?(?:s\.?d\.?\b|standard deviation)|\bmean\s*\(?\s*±?\s*sd\b|standard deviation|\bS\.?D\.?\b")


@dataclass
class Facts:
    software: list = field(default_factory=list)      # [(name, version, vendor)]
    tests: list = field(default_factory=list)
    posthoc: list = field(default_factory=list)
    normality: bool = False
    variance: bool = False
    power: bool = False
    effect: bool = False
    dispersion: str = ""                                # "SD", "SEM", "both" or ""
    n: list = field(default_factory=list)               # numbers found
    alpha: str = ""
    p000: list = field(default_factory=list)            # (paragraph index, matched text)
    p_exact: int = 0
    p_thresh: int = 0
    section: list = field(default_factory=list)         # paragraph indices of the Statistical analysis section
    section_head: int = -1

    @property
    def n_group(self):
        if not self.n:
            return 0
        from collections import Counter
        return Counter(self.n).most_common(1)[0][0]

    section_text: str = ""


def _version(text, start):
    seg = text[start:start + 60]
    m = re.match(r"[\s,(]*(?:(?:prism|statistics|software|for windows|graphpad|ibm|inc\.?)[\s,(]*)*(?:version|ver\.?|v\.?)?\s*"
                 r"([1-9]\d*(?:\.\d+){0,2}[a-z]?)\b(?!\s*%)", seg, re.I)
    return m.group(1) if m else ""


def find_software(text: str) -> list:
    out = []
    for name, pat, vendor in SOFTWARE:
        m = re.search(pat, text, re.I if name not in ("R", "JMP", "JASP", "SAS") else 0)
        if not m:
            continue
        if name == "Microsoft Excel" and not re.search(r"excel\s*(?:\d|software|spreadsheet|20\d\d|365)|microsoft excel", text, re.I):
            continue
        if name == "OriginPro" and re.search(r"origin(?:al|ally|ated|ating)?", m.group(0), re.I) is None:
            continue
        out.append((name, _version(text, m.end()), vendor))
    return out


def section_indices(paragraphs, styles=None) -> tuple[int, list]:
    """Index of the 'Statistical analysis' heading and the paragraphs that belong to it."""
    styles = styles or [""] * len(paragraphs)
    for i, p in enumerate(paragraphs):
        if STAT_HEAD.match(p or ""):
            body = []
            for j in range(i + 1, len(paragraphs)):
                t = (paragraphs[j] or "").strip()
                if not t:
                    if body:
                        break
                    continue
                st = (styles[j] if j < len(styles) else "") or ""
                if st.lower().startswith(("heading", "title")) or (len(t) < 70 and not t.endswith((".", ":"))):
                    break
                body.append(j)
            return i, body
        if INLINE_STAT_HEAD.match(p or ""):
            return i, [i]
    for i, p in enumerate(paragraphs):        # no heading: the paragraph that describes the tests
        if re.search(r"(?:data|results|values)\s+(?:are|were)\s+(?:expressed|presented|shown)\s+as", p or "", re.I) and \
                re.search(r"anova|t[- ]test|kruskal|mann|tukey|signific", p or "", re.I):
            return -1, [i]
    return -1, []


def facts(doc) -> Facts:
    text = doc.text
    F = Facts()
    F.software = find_software(text)
    low = text.lower()
    for k, pat in TESTS.items():
        if re.search(pat, low):
            F.tests.append(k)
    if "paired t-test" in F.tests and not re.search(r"(?<!paired )(?:student'?s?\s*|unpaired\s+|independent)\s*t[- ]?test", low):
        F.tests.remove("Student's t-test") if "Student's t-test" in F.tests else None
    if "two-way ANOVA" in F.tests and not re.search(r"one[- ]way", low) and "one-way ANOVA" in F.tests:
        if not re.search(r"(?<!two[- ]way )(?<!two-way )\banova\b", low.replace("two-way anova", "").replace("two way anova", "")):
            F.tests.remove("one-way ANOVA")
    for k, pat in POSTHOC.items():
        if re.search(pat, low):
            F.posthoc.append(k)
    F.normality = bool(re.search(NORMALITY, low))
    F.variance = bool(re.search(VARIANCE, low))
    F.power = bool(re.search(POWER, low))
    F.effect = bool(re.search(EFFECT, text))
    sem, sd = bool(SEM_RE.search(text)), bool(SD_RE.search(text))
    F.dispersion = "both" if sem and sd else "SEM" if sem else "SD" if sd else ""
    for r in N_RE:
        for m in r.finditer(text):
            v = m.group(1).lower()
            v = NUM_WORDS.get(v, v)
            try:
                v = int(v)
            except ValueError:
                continue
            if 2 <= v <= 200:
                F.n.append(v)
    m = ALPHA.search(text)
    if m:
        F.alpha = next(g for g in m.groups() if g)
    for i, p in enumerate(doc.paragraphs):
        for m in P000.finditer(p):
            F.p000.append((i, m.group(0)))
    F.p_exact = len(P_EXACT.findall(text)) - len(F.p000)
    F.p_thresh = len(P_THRESH.findall(text))
    F.section_head, F.section = section_indices(doc.paragraphs, doc.styles)
    F.section_text = " ".join(doc.paragraphs[i] for i in F.section)
    return F


# ----------------------------------------------------------------------------- tables of mean ± SD


CELL = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s*(?:±|\+/-|\+-)\s*(\d+(?:[.,]\d+)?)\s*(?:\^)?\s*([*#$@†‡§a-zA-Z,\s]*?)\s*$")


@dataclass
class Cell:
    mean: float
    err: float
    marks: str            # symbols written by the authors (*, #, a/b/c …)
    text: str
    pos: tuple = ()       # (table index, row, column)


@dataclass
class Marker:
    name: str
    groups: list          # group labels in order
    cells: dict           # group → Cell
    n: dict = field(default_factory=dict)
    table: int = 0


def _num(s):
    return float(s.replace(",", "."))


def _parse_cell(s):
    m = CELL.match((s or "").replace(" ", " "))
    if not m:
        return None
    marks = re.sub(r"\s|,", "", m.group(3) or "")
    if marks and not re.fullmatch(r"[*#$@†‡§]+|[a-e]+", marks):
        return None
    return Cell(_num(m.group(1)), _num(m.group(2)), marks, s.strip())


def markers_from_tables(tables) -> list:
    """Each column (or row) of mean ± SD cells becomes one marker with the group labels of the other axis."""
    from ..plots.figures import is_control
    out = []
    for ti, grid in enumerate(tables):
        if len(grid) < 3:
            continue
        width = max(len(r) for r in grid)
        G = [list(r) + [""] * (width - len(r)) for r in grid]
        parsed = [[_parse_cell(c) for c in r] for r in G]
        hits = sum(1 for r in parsed for c in r if c)
        if hits < 4:
            continue
        rows_with = [i for i, r in enumerate(parsed) if sum(1 for c in r if c) >= 1]
        cols_with = [j for j in range(width) if sum(1 for r in parsed if r[j]) >= 1]
        head_row = max(0, rows_with[0] - 1)
        label_col = 0 if 0 not in cols_with else None
        row_labels = {i: G[i][label_col] if label_col is not None else f"Row {i}" for i in rows_with}
        col_labels = {j: " ".join(G[r][j] for r in range(0, rows_with[0]) if G[r][j]).strip() or f"Column {j}" for j in cols_with}
        n_col = next((j for j in range(width) if re.fullmatch(r"(?i)n|no\.?|number", G[head_row][j].strip())), None)
        groups_are_rows = sum(is_control(v) for v in row_labels.values()) >= sum(is_control(v) for v in col_labels.values())
        if groups_are_rows:
            for j in cols_with:
                cells = {row_labels[i]: parsed[i][j] for i in rows_with if parsed[i][j]}
                for i in rows_with:
                    if parsed[i][j]:
                        parsed[i][j].pos = (ti, i, j)
                n = {}
                if n_col is not None:
                    for i in rows_with:
                        try:
                            n[row_labels[i]] = int(float(G[i][n_col]))
                        except ValueError:
                            pass
                if len(cells) >= 2:
                    out.append(Marker(col_labels[j], list(cells), cells, n, ti))
        else:
            for i in rows_with:
                cells = {col_labels[j]: parsed[i][j] for j in cols_with if parsed[i][j]}
                for j in cols_with:
                    if parsed[i][j]:
                        parsed[i][j].pos = (ti, i, j)
                if len(cells) >= 2:
                    out.append(Marker(row_labels[i], list(cells), cells, {}, ti))
    return out
