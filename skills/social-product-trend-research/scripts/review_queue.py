"""Rank dated, field-checked items for reading. Scores never decide admission."""
from collections import defaultdict
import math
import random
import re
import unicodedata


PATTERNS = {
    "obstacle": r"\b(?:stuck|sticking|jam\w*|slip\w*|leak\w*|loos\w*|pinch\w*|broke\w*|snapp\w*|strip\w*|crack\w*|clog\w*|tear\w*|torn|fray\w*|wear\w*|worn|uncomfortable|hurt\w*|sag\w*|rattl\w*|tangl\w*|scrat\w*|bent|rust\w*|mold\w*|fail\w*|mess\w*|annoy\w*|trouble|difficult|struggl\w*|flimsy|unstable|incompatible|unusable|won't|can't|cannot|doesn't|does not|keeps?|hard to|too \w+|no (?:room|space)|no cabe|se rompe|cassé|ne tient pas|kaputt|passt nicht|não cabe)\b|破损|卡住|难以|不便|入らな|壊れ|불편",
    "account": r"\b(?:i|i'm|i've|my|our|we|mine|ours|mi|me|je|mon|ma|j'ai|ich|mein\w*|eu|minha|meu)\b|我|困って|使って|제가",
    "action": r"\b(?:clean|mount|tighten|hold|carry|fit|clip|attach|secure|hang|sto[rw]|keep|pack|slid|pull|push|protect|open|close|wash|replac|remov|cover|fix|repair|adapt|install|chang|cut|dry|fold|adjust|organis|organiz|lift|reach|grip|lock|seal|drain|transport|support|prevent|stop|abrir|limpiar|nettoyer|ranger|öffnen|limpar)\w*\b|清洗|安装|固定|開け|収納|정리",
    "workaround": r"\b(?:tried|trying|instead|workaround|alternative|even with|already|still|had to|end(?:ed)? up|again|every time|returned|switched|using|diy|homemade|made my own|probé|essayé|versucht|tentei)\b|試した|代用|尝试|反复",
    "constraint": r"\b(?:\d+(?:[./]\d+)?\s?(?:mm|cm|inch\w*|ft|feet|lbs?|kg|oz|gallons?|hours?|minutes?|days?|times?|weeks?|years?)|narrow|small|tiny|thick|thin|inside|underneath|without|between|limited|space|overnight|portable|compact|heavy|size|tight|waterproof|one.hand\w*)\b|厘米|狭い|防水",
    "ask": r"\b(?:how (?:do|can|would)|does anyone|looking for|any tips|is there|need|want|wish|recommend\w*|any ideas|busco|suche|cherche)\b|\?|？",
    "sales": r"\b(?:link in bio|shop now|affiliate|promo code|sponsored|use code|black friday|giveaway|for sale)\b",
    "service": r"\b(?:contractor|landlord|insurance|who (?:do|should) i (?:hire|call)|permit|home inspector|quote for)\b",
}
PATTERNS = {k: re.compile(v, re.I) for k, v in PATTERNS.items()}


def priority(text):
    """Return a transparent reading priority, including evidence of negative signals."""
    text = " ".join(unicodedata.normalize("NFKC", text).replace("’", "'").split())
    hits = {k for k, pattern in PATTERNS.items() if pattern.search(text)}
    weights = dict(obstacle=4, account=2, action=3, workaround=3, constraint=2, ask=1, sales=-4, service=-3)
    points = sum(weights[k] for k in hits)
    if {"obstacle", "action", "account"} <= hits:
        points += 3
    if len(text) < 40:
        hits.add("short")
    return points, sorted(hits)


def stratified(items, per_platform, seed):
    """SRS without replacement in mutually exclusive platform × state × score strata."""
    rng = random.Random(seed)
    groups = defaultdict(lambda: defaultdict(list))
    seen = set()
    for row in items:
        name = row["platform"], row["id"]
        if name in seen:
            raise ValueError("deduplicate the audit population first")
        seen.add(name)
        groups[row["platform"]][(row["state"], row["band"])].append(row)
    out = []
    for platform, strata in sorted(groups.items()):
        total = sum(map(len, strata.values()))
        n = min(total, per_platform)
        if n < len(strata):
            raise ValueError("sample size must cover every nonempty stratum")
        sizes = {k: 1 for k in sorted(strata)}
        for _ in range(n - len(strata)):
            k = max((k for k in sizes if sizes[k] < len(strata[k])),
                    key=lambda k: len(strata[k]) * n / total - sizes[k])
            sizes[k] += 1
        for k, count in sizes.items():
            population = sorted(strata[k], key=lambda x: x["id"])
            for x in rng.sample(population, count):
                out.append(dict(x, population=len(population), sampled=count, probability=count/len(population),
                                weight=len(population)/count, seed=seed))
    return out


def agreement(pairs):
    """Unweighted Cohen's kappa before adjudication, null when undefined."""
    from collections import Counter
    n = len(pairs)
    if not n:
        return {"n": 0, "agreement": None, "kappa": None}
    a, b = (Counter(x) for x in zip(*pairs))
    actual = sum(x == y for x, y in pairs) / n
    expected = sum(v * b[k] for k, v in a.items()) / n**2
    return {"n": n, "agreement": round(actual, 5),
            "kappa": None if math.isclose(expected, 1) else round((actual - expected)/(1-expected), 5)}
