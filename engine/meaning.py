"""Local, literal warning signals. Never rewrite the speaker or claim entailment."""

import re
import unicodedata

from .paths import require

COUNT = re.compile(
    r"(?:[零〇一二两三四五六七八九十百]+点[零〇一二三四五六七八九]+|[零〇一二两三四五六七八九十百]+|半|\d+(?:\.\d+)?)(?=泵|滴|层|遍|次|下|颗|粒|指|厘米|毫米|分钟|秒|克|号|格|勺|倍|毫升|成|cm|mm|ml|g\b)"
)
DIGITS = dict(zip("零〇一二两三四五六七八九", "001223456789"))
NEG = re.compile(
    "并非|不宜|不能|不太适合|不适合|不适用|不要|不用|不建议|不会|不必|不该|不可|别|没法|避免|无需|切忌|并不|不是|不需要|不可以|不推荐|不妨|禁止|千万不|不(?=[涂画拉扫拍点带用往向适抹])"
)
AXES = {
    "分型": r"(?:长|短|圆|方|菱形|心形|偏长|偏短)脸|脸(?:型)?(?:偏)?[长短圆宽]|宽眼距|窄眼距|眼距(?:偏|过)?[宽窄]|内双|单眼皮|双眼皮|油皮|干皮|混油|混干|中性皮|敏感肌|偏干|偏油",
    "冷暖明暗": r"(?:偏|最|过|太|更|略|稍)?[冷暖亮暗深浅]|黄调|粉调|中性调",
    "方向与落点": r"(?:往|向|朝|靠|偏|移到)[里外内上下左右前后]|[上下左右内外][方部边侧端眼眉脸颊收扩提移扫压]|眼[头尾]|眉[头尾峰]|鼻[翼头尖梁]|眼[上下]|凸起|凹陷|鼓包|颧骨|泪沟|卧蚕|下颌|睫毛根",
    "用量单位": r"(?<=\d)(?:泵|滴|层|遍|次|下|颗|粒|指|厘米|毫米|分钟|秒|克|号|格|勺|倍|毫升|成|cm|mm|ml|g\b)",
    "色号": r"(?<![a-z0-9])(?:[a-z]{1,4}\d+[a-z]*|\d+[a-z]+\d+)(?![a-z0-9])",
}
SIGNALS = re.compile(
    r"如果|只有|除非|前提|针对|不一定|未必|不是所有|仅限|因人而异|先别|才适合|才可以|不然|否则|再|到这里|停手|为止|退一步|照镜|只给|只想|就停|至少|最多|不用|我自己|说反|说错|薄薄"
)
GESTURE = re.compile(
    r"刷|抿|晕|扫|贴|拍开|压|提拉|抬眼|按[一下两住]|带开|涂|手指|指腹|点在|点上|再点|上脸|松手|离手|落笔|往里|带一点|画[眉眼唇]|[抹推]开"
)
PRODUCT = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9.&'’/_+-]*(?: +[A-Za-z0-9][A-Za-z0-9.&'’/_+-]*)*"
)
BOUNDARY = "，。！？；：,.:;!?"


def value(m):
    x = m.group()
    if x == "半":
        return "0.5"
    if x[0].isdigit():
        return x.rstrip("0").rstrip(".") if "." in x else x
    whole, _, frac = x.partition("点")
    n = 0
    total = 0
    for c in whole:
        if c in "十百":
            total += (n or 1) * (10 if c == "十" else 100)
            n = 0
        else:
            n = n * 10 + int(DIGITS[c])
    part = "".join(DIGITS[c] for c in frac).rstrip("0")
    return str(n + total) + ("." + part if part else "")


def canonical(x):
    return COUNT.sub(value, unicodedata.normalize("NFKC", x).casefold())


def salient(text):
    x = canonical(text)
    return bool(
        NEG.search(x)
        or SIGNALS.search(text)
        or re.search(r"\d", x)
        or any(re.search(p, x) for p in AXES.values())
    )


def differences(text, heard):
    a, b = canonical(text), canonical(heard)
    findings = []

    def polarity(x):
        return [
            (m.group(), re.findall(AXES["分型"], x[: m.start()])[-1:])
            for m in NEG.finditer(x)
        ]

    if polarity(a) != polarity(b):
        findings.append("核对否定与适用条件")
    if re.findall(r"\d+(?:\.\d+)?", a) != re.findall(r"\d+(?:\.\d+)?", b):
        findings.append("核对用量或色号")
    for name, rx in AXES.items():
        if re.findall(rx, a) != re.findall(rx, b):
            findings.append("核对" + name)
    if re.findall(r"仅限|只有|除非|只给|未必|如果|不一定|针对|前提", a) != re.findall(
        r"仅限|只有|除非|只给|未必|如果|不一定|针对|前提", b
    ):
        findings.append("核对限定词")

    def sequence(t):
        return re.findall(r"(?:先|再|然后|最后)([\u4e00-\u9fa5]{1,2})", t)

    if sequence(a) != sequence(b) and ("先" in a or "先" in b):
        findings.append("核对操作顺序")
    return findings


def normalize_spacing(s):
    s = " ".join(s.split()).replace("-->", "→")
    return re.sub(r"(?<![A-Za-z0-9.+&'’/_-]) | (?![A-Za-z0-9])", "", s)


def legal_breaks(text, terms=()):
    blocked = set()
    for m in PRODUCT.finditer(text):
        blocked.update(range(m.start() + 1, m.end()))
    for term in terms:
        if not term:
            continue
        for m in re.finditer(re.escape(term), text):
            blocked.update(range(m.start() + 1, m.end()))
    return [
        p
        for p in range(1, len(text) + 1)
        if p not in blocked and (p == len(text) or text[p] not in BOUNDARY + "、）】”")
    ]


def split(text, terms):
    breaks = legal_breaks(text, terms)
    offset = 0
    while offset < len(text):
        possible = [p for p in breaks if offset < p <= offset + 15]
        stop = possible[-1] if possible else next(p for p in breaks if p > offset)
        if stop < len(text):
            natural = [
                p
                for p in possible
                if p - offset >= 5 and text[p - 1] in BOUNDARY + "、"
            ]
            if natural:
                stop = natural[-1]
        yield text[offset:stop]
        offset = stop


def trim_row(r, a, b, i):
    """Only accept a smaller ASR interval at a verified token and clause edge."""
    if a - 0.025 <= r["start"] and b + 0.025 >= r["stop"]:
        return r
    tokens = r.get("words", [])
    problem = f"选段 {i} 可能切到半句话，复听后调整入出点"
    require(bool(tokens), problem)
    selected = [
        j for j, (t, u, _) in enumerate(tokens) if a - 0.001 <= (t + u) / 2 < b + 0.001
    ]
    require(bool(selected), problem)
    x, y = selected[0], selected[-1] + 1
    for j in (x, y):
        if 0 < j < len(tokens):
            prior = tokens[j - 1]
            nxt = tokens[j]
            require(
                prior[2].rstrip().endswith(tuple(BOUNDARY))
                or nxt[0] - prior[1] >= 0.25,
                problem,
            )
    chosen = tokens[x:y]
    require(chosen[0][0] >= a - 0.025 and chosen[-1][1] <= b + 0.025, problem)
    return dict(
        r,
        start=max(a, chosen[0][0]),
        stop=min(b, chosen[-1][1]),
        words=chosen,
        text="".join(t[2] for t in chosen),
    )
