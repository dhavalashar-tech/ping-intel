"""Numbers and promises in a written line, in any script. English, Hindi, Marathi and Roman Hindi words are known here;
other languages are covered only by their digits, so there an AI reader must agree before a line is published.

This is the second fence. The first is that the writer isn't asked for numbers at all: code prints every count itself.
"""
from __future__ import annotations

import difflib
import unicodedata


def plain(text: str) -> str:
    """One working copy to search in: same letter forms, ordinary digits, nothing invisible. The original is never changed."""
    out = []
    for c in unicodedata.normalize("NFKC", str(text)):
        d = unicodedata.decimal(c, None)
        out.append(str(d) if d is not None else "" if unicodedata.category(c) == "Cf" else c)
    return unicodedata.normalize("NFC", "".join(out)).lower().replace("\u093c", "")          # nukta: ज़ and ज are the same word here


def words(text: str) -> list[str]:
    """Words with their vowel signs. Python's own \\w cuts रसोई after रस."""
    out, w = [], ""
    for c in plain(text):
        if unicodedata.category(c)[0] in "LMN" or c in "%'" and w:
            w += c
        elif c in ".," and w and w[-1].isdigit():
            w += c                                       # 1,234 and 4.5
        else:
            out.append(w)
            w = ""
    return [x for x in (y.strip(".,'") for y in out + [w]) if x]


def spans(text: str) -> list[tuple[str, int, int]]:
    """The words of the original with where they stand, so a quote can be found whatever its commas and capitals."""
    out, start = [], None
    for i, c in enumerate(str(text) + " "):
        if unicodedata.category(c)[0] in "LMN":
            start = i if start is None else start
        elif start is not None:
            out.append((plain(text[start:i]), start, i))
            start = None
    return out


def has(text: str, phrase: str) -> bool:
    a, b = words(text), words(phrase)
    return bool(b) and any(a[i:i + len(b)] == b for i in range(len(a) - len(b) + 1))


def _set(s: str) -> set[str]:
    return set(plain(s).split())


_EN = "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million lakh crore dozen"
NUMBERS = _set(_EN + """
 दो तीन चार पांच पाँच छह छः सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस तीस चालीस पचास साठ सत्तर अस्सी नब्बे सौ हजार लाख करोड़
 दोन पाच सहा नऊ दहा अकरा बारा तेरा चौदा पंधरा सोळा सतरा अठरा एकोणीस वीस चाळीस पन्नास ऐंशी नव्वद शंभर शे कोटी
 teen chaar paanch panch saat aath nau das gyarah barah terah chaudah pandrah solah satrah atharah unnis unees bees tees chalis pachas sau hazaar hazar hajar karod""")
ONE = _set("one एक ek")
HUGE = _set("hundreds thousands millions lakhs crores dozens सैकड़ों हजारों लाखों करोड़ों शेकडो हजारो लाखो saikdo saikdon hazaro hazaron hajaro lakho lakhon")
ALL = _set("everyone everybody nobody majority सब सबको सभी सबने ज्यादातर अधिकतर अधिकांश सगळे सगळ्यांना सगळ्यांनी सर्वांना सर्वांनी सर्वजण बहुतेक sab sabko sabhi sabne zyadatar jyadatar adhiktar")
PEOPLE = tuple(_set("viewer people person fans commenter audience user दर्शक लोग लोक प्रेक्षक जण व्यूअर log logo darshak prekshak"))
COMMENT = tuple(_set("comment टिप्पणि टिप्पणी टिप्पण्या कमेंट कमेन्ट कॉमेंट"))
WANT = tuple(_set("want ask request need demand love beg चाह मांग माँग पूछ हव मागत मागित मागण विचार maang mang chah pooch puch"))
RESULT = tuple(_set("view subscriber subs ctr reach growth revenue income earning impression retention engagement व्यू सब्सक्राइब सबस्क्राइब सबस्क्राय सब्सक्राय कमाई ग्रोथ उत्पन्न रीच kamai"))
RISE = tuple(_set("increas rais boost doubl tripl grow improv gain explod skyrocket surg viral jump shoot soar blow दोगुन दुगुन तिगुन बढ वाढ दुप्पट तिप्पट वायरल व्हायरल dugn dogun badh"))
SURE = _set("will guaranteed guarantee guarantees certain certainly definitely surely sure always पक्का जरूर निश्चित गारंटी नक्की हमखास होंगे होगा होगी जाएंगे जाएँगे जाएगा जाएगी जायेंगे होतील होईल वाढतील वाढेल बढेंगे बढेगा pakka zaroor zarur jaroor honge hoga hogi jayenge jaenge jayega badhenge badhega")
HEDGE = _set("test compare whether if may might could can see check measure शायद सकता सकते सकती shayad sakta sakte sakti kadachit कदाचित शकते शकतात")
STATES = _set("raises increases boosts doubles triples grows improves explodes shoot soar explode skyrocket")          # said as a fact, no "may"
PAST = _set("grew grown rose have has had was were did हुए हुआ थे था झाले झाली hua hue tha the")
OF = (("of",), ("out", "of"), ("में", "से"), ("मे", "से"), ("mein", "se"), ("me", "se"), ("mai", "se"))
CROWD = ("bulk of", "tons of people", "tons of viewers", "lots of people", "lots of viewers", "loads of people", "हर कोई", "हर किसी", "बहुत सारे लोग", "बहुत सारे लोगों", "प्रत्येकाला", "प्रत्येकजण", "खूप लोकांना", "har koi", "har kisi", "bahut saare log", "bahut saare logon")
PCT = _set("% percent percentage प्रतिशत फीसदी टक्के टक्क्यांनी taka fisadi")
SERVES = _set("for serves serving के लिए साठी ke liye")


def _num(w: str) -> bool:
    return w in NUMBERS or w in ONE or w.replace(",", "").replace(".", "", 1).rstrip("%").isdigit()


def _loose(w: str) -> bool:
    """'ninteen', 'twnty': only trusted next to another number."""
    return _num(w) or len(w) >= 5 and bool(difflib.get_close_matches(w, [x for x in _EN.split() if len(x) >= 5], 1, .86))


def _int(w: str) -> int | None:
    w = w.replace(",", "")
    return int(w) if w.isdigit() else None


def _like(w: str, stems) -> bool:
    return any(w.startswith(s) for s in stems)


def _person(w: str) -> bool:                             # "login", "logo" are not "log"
    return w in ("log", "logo", "logon") or _like(w, [s for s in PEOPLE if s not in ("log", "logo")])


def _pairs(ws: list[str]) -> list[tuple[str, str]]:
    """'9 of 48', '48 में से 9', '48 टिप्पण्यांपैकी 9' -> (part, whole)"""
    out = []
    for i, w in enumerate(ws):
        for of in OF:
            if tuple(ws[i:i + len(of)]) != of or not i:
                continue
            after = next((x for x in ws[i + len(of):i + len(of) + 2] if _loose(x)), None)
            before = next((x for x in reversed(ws[max(0, i - (1 if of[-1] == "of" else 3)):i]) if _loose(x)), None)
            if before and after:
                out.append((before, after) if of[-1] == "of" else (after, before))
        if w.endswith("पैकी"):
            before = w[:-4] if _loose(w[:-4]) or w[:-4] else None
            before = before if before and _loose(before) else next((x for x in reversed(ws[max(0, i - 3):i]) if _loose(x)), None)
            after = next((x for x in ws[i + 1:i + 3] if _loose(x)), None)
            if before and after:
                out.append((after, before))
    return out


def promise(text: str) -> str:
    """A result nobody can know yet, stated as certain. '' when there is none."""
    ws = words(text)
    result, rise = any(_like(w, RESULT) and not _person(w) for w in ws), any(_like(w, RISE) for w in ws)
    past = any(w in PAST or w.endswith("ed") and _like(w, RISE) for w in ws)          # "views grew by 40%" is data, and checked as data
    times = any(w[:-1].replace(".", "", 1).isdigit() and w.endswith("x") for w in ws)
    sure = any(w in SURE for w in ws) or has(text, "going to") or has(text, "bound to") or has(text, "expect a")
    hedge = any(w in HEDGE for w in ws)
    share = any(w in PCT or w.endswith("%") for w in ws)
    if (rise or times) and sure and (result or not hedge) or result and not hedge and (times and not past or rise and any(w in STATES for w in ws) or rise and share and not past):
        return "it promises a result that nobody can know yet"
    return ""


def outcome(text: str) -> bool:
    """Whether views, subscribers, engagement, income or watch time come up at all."""
    ws = words(text)
    return any(_like(w, RESULT) and not _person(w) for w in ws) or has(text, "watch time")


def crowd(text: str) -> str:
    """'19 of 20 viewers', 'hundreds of people': nobody counted people, only comments. For the tools whose text may hold other numbers."""
    ws = words(text)
    if any(_person(w) for w in ws) and _pairs(ws) or any(w in HUGE and any(_person(x) for x in ws[i + 1:i + 3]) for i, w in enumerate(ws)) \
            or any(all(not x.isascii() or x.isalpha() for x in p) and any(_like(w, WANT) for w in ws) for p in _pairs(ws)):
        return "it says how many people, which nobody counted"
    return ""


def problems(text: str, field: str = "finding", facts=(), seen=()) -> list[str]:
    """field: "action" for advice and ideas, anything else for statements. facts: [{"n": 9, "of": 48, "people": 8}] the counts this line
    may state. seen: plain numbers that stand in the comments it quotes."""
    ws, act, out = words(text), field == "action", []
    if promise(text):
        out.append(promise(text))
    people, comment, want = any(_person(w) for w in ws), any(_like(w, COMMENT) for w in ws), any(_like(w, WANT) for w in ws)
    if (big := next((x for x in CROWD if has(text, x)), "")) and (not act or want):
        out.append(f"'{big}' is a claim about the whole audience that the count doesn't show")
    of_all = {(f["n"], f["of"]) for f in facts}
    used = set()
    for a, b in _pairs(ws):
        used |= {a, b}
        if (_int(a), _int(b)) in of_all and comment and not people:
            continue
        if act and not (people or comment or want):
            continue                                     # "try 2 of the 3 titles" is a plan
        out.append("it counts people, but only comments were counted" if people else f"'{a} of {b}' is not a count from the comments")
    for i, w in enumerate(ws):
        near = ws[max(0, i - 2):i] + ws[i + 1:i + 3]
        if w in HUGE or w in ALL and (not act or want) or w == "most" and any(_person(x) or _like(x, COMMENT) for x in ws[i + 1:i + 4]) \
                or w == "all" and any(_person(x) for x in ws[i + 1:i + 3]) or w == "number" and ws[i - 1:i] and ws[i - 1] in ("huge", "large", "big", "massive"):
            out.append(f"'{w}' is a claim about the whole audience that the count doesn't show")
        elif w in ("half", "आधे", "अर्धे", "अर्ध्याहून", "अर्ध्या", "aadhe") and any(_person(x) or _like(x, COMMENT) for x in ws[i + 1:i + 5]):
            out.append("it states a share of the audience, but only comments were counted")
        elif w in PCT or w.endswith("%"):
            n = _int(w.rstrip("%")) if w not in PCT else _int(ws[i - 1]) if i else None
            if not any(n == round(100 * f["n"] / f["of"]) for f in facts if f["of"]) and not (act and not (people or comment or want)):
                out.append(f"'{n if n is not None else ws[i - 1] if i else ''}%' is not a share from the comments")
        elif _num(w) and w not in used and not (w in ONE):
            v = _int(w)
            if any(_person(x) for x in near):
                if not (act and any(x in SERVES for x in ws[max(0, i - 2):i] + ws[i + 1:i + 5])):
                    out.append("it counts people, but only comments were counted")
            elif any(_like(x, COMMENT) for x in ws[i + 1:i + 4]):
                if v not in {f["n"] for f in facts} | {f["of"] for f in facts}:
                    out.append(f"'{w}' is not a count from the comments")
            elif not act and v is not None and v not in seen:
                out.append(f"'{w}' is not in the comments it quotes")
            elif not act and v is None and want:
                out.append(f"'{w}' is not a count from the comments")
    return list(dict.fromkeys(out))
