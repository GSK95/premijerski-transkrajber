"""Titlovi iz vremena reči + transliteracija srpskog.

Segmentacija i tajming su isti kao u "Create captions" (SRT Whisper): dinamičko programiranje
bira najbolje prelome, a ivice titlova se zaokružuju na frejm sekvence.
"""
from __future__ import annotations

import bisect
import math
import re
from fractions import Fraction
from typing import List, Optional

# ---------------------------------------------------------------------------
# Transliteracija
# ---------------------------------------------------------------------------
_CYR2LAT = {
    "А": "A", "Б": "B", "В": "V", "Г": "G", "Д": "D", "Ђ": "Đ", "Е": "E", "Ж": "Ž", "З": "Z",
    "И": "I", "Ј": "J", "К": "K", "Л": "L", "Љ": "Lj", "М": "M", "Н": "N", "Њ": "Nj", "О": "O",
    "П": "P", "Р": "R", "С": "S", "Т": "T", "Ћ": "Ć", "У": "U", "Ф": "F", "Х": "H", "Ц": "C",
    "Ч": "Č", "Џ": "Dž", "Ш": "Š",
}
_CYR2LAT.update({k.lower(): v.lower() for k, v in list(_CYR2LAT.items())})
_SR_CYR = {k: v for k, v in _CYR2LAT.items()}
# Ruska/ukrajinska/makedonska slova koja Whisper ponekad ubaci u srpski
_CYR2LAT.update({"Й": "J", "й": "j", "Ы": "I", "ы": "i", "Э": "E", "э": "e", "Ю": "Ju", "ю": "ju",
                 "Я": "Ja", "я": "ja", "Щ": "Šč", "щ": "šč", "Ь": "", "ь": "", "Ъ": "", "ъ": "",
                 "Ё": "Jo", "ё": "jo", "Ї": "Ji", "ї": "ji", "Є": "Je", "є": "je", "І": "I", "і": "i",
                 "Ѓ": "Đ", "ѓ": "đ", "Ќ": "Ć", "ќ": "ć", "Ѕ": "Dz", "ѕ": "dz"})

_LAT2CYR_DI = {"Lj": "Љ", "LJ": "Љ", "lj": "љ", "Nj": "Њ", "NJ": "Њ", "nj": "њ",
               "Dž": "Џ", "DŽ": "Џ", "dž": "џ"}
_LAT2CYR = {v: k for k, v in _SR_CYR.items() if len(v) == 1}
# reči u kojima nj/dž/lj NISU jedno slovo
_SPLIT_DI = re.compile(r"(?i)\b(in)(j)(?=ekci|ekt)|\b(kon)(j)(?=ug|unk)|\b(tan)(j)(?=ug)|\b(na)(d)(?=ž)|\b(o)(d)(?=ž)|\b(po)(d)(?=ž)|\b(pre)(d)(?=ž)")


def to_latin(text: str) -> str:
    out = []
    for i, ch in enumerate(text):
        r = _CYR2LAT.get(ch, ch)
        # "ЉУБАВ" -> "LJUBAV", ali "Љубав" -> "Ljubav"
        if len(r) == 2 and r[0].isupper():
            nxt, prv = text[i + 1:i + 2], text[i - 1:i] if i else ""
            if (nxt.isalpha() and nxt.isupper()) or (not nxt.isalpha() and prv.isalpha() and prv.isupper()):
                r = r.upper()
        out.append(r)
    return "".join(out)


def to_cyrillic(text: str) -> str:
    # granica između dva slova koja se ne spajaju (injekcija, nadživeti)
    text = _SPLIT_DI.sub(lambda m: "\u200c".join(g for g in m.groups() if g) + ("\u200c" if m.group(0)[-1] in "dD" else ""), text)
    out, i = [], 0
    while i < len(text):
        two = text[i:i + 2]
        if two in _LAT2CYR_DI:
            out.append(_LAT2CYR_DI[two])
            i += 2
            continue
        if text[i] != "\u200c":
            out.append(_LAT2CYR.get(text[i], text[i]))
        i += 1
    return "".join(out)


_FOREIGN = re.compile(r"[qwxyQWXY]|https?:|www\.|@")


def transliterate(text: str, script: str) -> str:
    if script == "latin":
        return to_latin(text)
    if script == "cyrillic":
        text = to_latin(text)
        # strane reči (YouTube, www...) ostaju latinicom
        return "".join(p if _FOREIGN.search(p) else to_cyrillic(p) for p in re.split(r"(\s+)", text))
    return text


# ---------------------------------------------------------------------------
# Preseti - iste vrednosti kao u "Create captions" (SRT Whisper)
# ---------------------------------------------------------------------------
PRESETS = {
    "mine": dict(max=28, lines=1, min_dur=3.0, gap=2, pause=0.45, max_dur=7.0, lead=40, hold=100, upper=True, strip_end=True),
    "premiere": dict(max=32, lines=1, min_dur=3.0, gap=2, pause=0.45, max_dur=7.0, lead=40, hold=100, upper=False, strip_end=False),
    "cinematic": dict(max=26, lines=2, min_dur=1.0, gap=2, pause=0.35, max_dur=5.0, lead=40, hold=120, upper=False, strip_end=False),
    "punchy": dict(max=14, lines=1, min_dur=0.35, gap=1, pause=0.25, max_dur=2.2, lead=30, hold=60, upper=True, strip_end=True),
    "karaoke": dict(max=12, lines=1, min_dur=0.3, gap=1, pause=0.2, max_dur=1.8, lead=30, hold=40, upper=True, strip_end=True),
    "story": dict(max=30, lines=2, min_dur=1.3, gap=2, pause=0.5, max_dur=6.0, lead=50, hold=150, upper=False, strip_end=False),
}

# Reč kojom titl ne treba da se završi (vezuje se za sledeću)
_FUNC_EN = ("a an the of to in on at for from with by and or but nor so yet as if than that this these those my your "
            "his her its our their is are was were be been am into onto over under about not no i you he she we they it")
_FUNC_SR = ("i a ali ili pa te ni niti da u na o po za od do iz s sa k ka uz kroz pri pre posle nad pod pred među zbog "
            "bez oko kod protiv prema ako kad kada dok jer što koji koja koje kojeg kojoj kojem čiji ne nije nisu je su "
            "sam si smo ste bi bih ću ćeš će ćemo ćete se me te ga mu joj ih im nas vas moj tvoj naš vaš njegov njen "
            "ovaj ova ovo taj ta to onaj ona ono neki neka neko svaki svaka kao samo već još vrlo veoma")
FUNC = set((_FUNC_EN + " " + _FUNC_SR).split())
# Reč ispred koje je prelom prirodan
BEFORE = set(("and but so because when while which who then or if as until after before "
              "i a ali ili pa jer kad kada dok ako da što koji koja koje koju gde zato nego već iako onda pošto čim").split())
SENT = re.compile(r'[.!?…]["\')\]”’“»]*$')
CLAUSE = re.compile(r'[,;:—–]["\')\]”’“»]*$')


def _rnd(x: float) -> int:
    return int(math.floor(x + 0.5))


def _clean(w: str) -> str:
    return re.sub(r"[^\w']", "", to_latin(w).lower())


def line_split(ws: List[str], mx: int) -> List[str]:
    """Najlepši prelom u dve linije; None-dužina se ne vraća - ako ne može da stane, jedna linija."""
    j = " ".join
    if len(j(ws)) <= mx or len(ws) < 2:
        return [j(ws)]
    best, bc = None, 1e9
    for k in range(1, len(ws)):
        a, b = j(ws[:k]), j(ws[k:])
        if len(a) > mx or len(b) > mx:
            continue
        c = abs(len(a) - len(b)) * 0.6
        if SENT.search(ws[k - 1]):
            c -= 4
        elif CLAUSE.search(ws[k - 1]):
            c -= 2.5
        if _clean(ws[k - 1]) in FUNC:
            c += 5
        if _clean(ws[k]) in BEFORE:
            c -= 1.5
        if len(a) > len(b):
            c += 0.8
        if c < bc:
            bc, best = c, [a, b]
    return best or []


def segment(W: List[dict], o: dict) -> List[tuple]:
    """Lista (i, j) opsega reči po titlu, sa najmanjom ukupnom cenom preloma."""
    n = len(W)
    if not n:
        return []
    cap = o["max"] * o["lines"] + (o["lines"] - 1)      # razmak na mestu preloma se ne vidi
    INF = 1e12
    best, frm = [INF] * (n + 1), [-1] * (n + 1)
    best[0] = 0.0
    for i in range(n):
        if best[i] >= INF:
            continue
        L, inner = -1, 0.0
        for j in range(i + 1, min(n, i + 40) + 1):
            w = W[j - 1]
            L += len(w["w"]) + 1
            if j - 1 > i:
                g = w["s"] - W[j - 2]["e"]
                if g > o["pause"]:
                    inner += (g - o["pause"]) * 14 + 3
                if SENT.search(W[j - 2]["w"]):
                    inner += 2.5                        # dve rečenice u istom titlu samo kad su kratke
            multi = j - i > 1
            if multi and L > cap:
                break
            dur = w["e"] - W[i]["s"]
            if multi and dur > o["max_dur"]:
                break
            if o["lines"] == 2 and multi and L > o["max"] and not line_split([x["w"] for x in W[i:j]], o["max"]):
                continue
            c = best[i] + 4 + inner
            last = w["w"]
            if j < n:
                nx = W[j]
                gap = nx["s"] - w["e"]
                if SENT.search(last):
                    c -= 3
                elif CLAUSE.search(last):
                    c -= 1.5
                else:
                    c += 1.5
                if gap > o["pause"]:
                    c -= min(gap, 1.2) * 5
                if _clean(last) in FUNC and not CLAUSE.search(last) and not SENT.search(last):
                    c += 6
                if _clean(nx["w"]) in BEFORE:
                    c -= 1
            sent_end = j == n or bool(SENT.search(last))
            c += (1 - min(1.0, L / cap)) ** 2 * (1.5 if sent_end else 5)
            if not multi and dur < 0.4 and not sent_end:
                c += 2
            if c < best[j]:
                best[j], frm[j] = c, i
    groups, j = [], n
    while j > 0:
        groups.append((frm[j], j))
        j = frm[j]
    return groups[::-1]


def _make_cap(ws: List[dict], o: dict) -> dict:
    toks = [x["w"] for x in ws]
    if o["upper"]:
        toks = [t.upper() for t in toks]
    if o["strip_end"] and not toks[-1].endswith("..."):
        toks[-1] = re.sub(r'[.,;:]+(["\')\]”’]*)$', r"\1", toks[-1])
    lines = (line_split(toks, o["max"]) if o["lines"] == 2 else None) or [" ".join(toks)]
    return {"s": ws[0]["s"], "e": ws[-1]["e"], "lines": lines}


# ---------------------------------------------------------------------------
# Frejmovi
# ---------------------------------------------------------------------------
_NTSC = {23.976: (24000, 1001), 29.97: (30000, 1001), 47.952: (48000, 1001), 59.94: (60000, 1001),
         119.88: (120000, 1001)}


def fps_fraction(fps: Optional[float]) -> Fraction:
    fps = float(fps or 0)
    if not 1 <= fps <= 1000:
        fps = 29.97
    for k, (a, b) in _NTSC.items():
        if abs(fps - a / b) < 0.005 or abs(fps - k) < 0.005:
            return Fraction(a, b)
    return Fraction(round(fps)) if abs(fps - round(fps)) < 0.005 else Fraction(fps).limit_denominator(1001)


def _frame_ms(f: int, fr: Fraction) -> int:
    """ms zaokružen naviše: i floor i round u Premiere-u pogode isti frejm."""
    return math.ceil(Fraction(f * 1000) / fr)


def finalize(caps: List[dict], o: dict, fps: Optional[float], end_limit: Optional[float] = None) -> List[dict]:
    """Lead/hold, minimalno trajanje i razmak u frejmovima; bez preklapanja."""
    fr = fps_fraction(fps)
    f = float(fr)
    lead, hold = o["lead"] / 1000.0, o["hold"] / 1000.0
    gap = max(0, int(o["gap"]))
    min_f = max(1, _rnd(o["min_dur"] * f))
    limit = _rnd(end_limit * f) if end_limit else None
    sF: List[int] = []
    for i, c in enumerate(caps):
        s = _rnd(max(0.0, c["s"] - lead) * f)
        sF.append(max(s, sF[i - 1] + 1 + gap) if i else s)
    out = []
    for i, c in enumerate(caps):
        spoken = _rnd((c["e"] + hold) * f)
        e = max(spoken, sF[i] + min_f)
        if limit is not None and spoken <= limit:
            e = min(e, max(limit, sF[i] + 1))           # titl ne visi preko kraja obeleženog dela
        if i + 1 < len(caps):
            e = min(e, sF[i + 1] - gap)
        e = max(e, sF[i] + 1)
        out.append({"start": _frame_ms(sF[i], fr) / 1000, "end": _frame_ms(e, fr) / 1000,
                    "text": "\n".join(c["lines"])})
    return out


def build_captions(words: List[dict], o: dict, fps: Optional[float] = None,
                   end_limit: Optional[float] = None) -> List[dict]:
    """words: [{start, end, word}] -> [{start, end, text}]; linije su razdvojene sa \\n."""
    o = {**PRESETS["mine"], **o}
    o["lines"] = 2 if int(o["lines"]) >= 2 else 1
    o["max"] = max(4, int(o["max"]))
    o["max_dur"] = max(0.5, float(o["max_dur"]))
    W: List[dict] = []
    for w in words:
        t = str(w.get("word", "")).strip()
        if not t:
            continue
        s, e = float(w["start"]), float(w["end"])
        if W and not re.search(r"\w", t):               # usamljena interpunkcija ide uz prethodnu reč
            W[-1]["w"] += t if t not in "-–—" else " " + t
            continue
        if W and not str(w["word"])[:1].isspace() and re.match(r"[-'’.,%]\w|%", t):
            W[-1]["w"] += t                             # nastavak iste reči ("COVID" + "-19")
            W[-1]["e"] = max(e, W[-1]["e"])
            continue
        W.append({"w": " ".join(t.split()), "s": s, "e": max(e, s + 0.01)})
    caps = [_make_cap(W[i:j], o) for i, j in segment(W, o)]
    return [c for c in finalize([c for c in caps if "".join(c["lines"]).strip()], o, fps, end_limit)]


# ---------------------------------------------------------------------------
# Stvarne granice govora (energija) -> preciznija vremena reči oko pauza
# ---------------------------------------------------------------------------
_HOP = 0.01


def speech_runs(x) -> List[list]:
    import numpy as np
    m = len(x) // 160
    if m < 6:
        return []
    e = (np.asarray(x[: m * 160], dtype="float32").reshape(m, 160) ** 2).mean(axis=1)
    db = 10.0 * np.log10((e[:-1] + e[1:]) / 2.0 + 1e-12)
    lo, hi = float(np.percentile(db, 10)), float(np.percentile(db, 95))
    mask = (db >= lo + max(6.0, 0.22 * (hi - lo))).astype("int8")
    d = np.diff(np.concatenate(([0], mask, [0])))
    runs: List[list] = []
    for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0]):
        a, b = float(a * _HOP), float(b * _HOP)
        if runs and a - runs[-1][1] < 0.08:
            runs[-1][1] = b
        else:
            runs.append([a, b])
    return [r for r in runs if r[1] - r[0] >= 0.05]


def refine(words: List[dict], runs: List[list], reach: float = 0.30) -> None:
    """Početak reči posle pauze i kraj reči pre pauze pomera na stvarni govor (menja na mestu)."""
    if not words or not runs:
        return
    starts, ends = [r[0] for r in runs], [r[1] for r in runs]

    def near(arr, x, ok):
        k, best = bisect.bisect_left(arr, x - reach), None
        while k < len(arr) and arr[k] <= x + reach:
            if ok(arr[k]) and (best is None or abs(arr[k] - x) < abs(best - x)):
                best = arr[k]
            k += 1
        return best

    orig = [(w["start"], w["end"]) for w in words]
    n = len(words)
    for i, w in enumerate(words):
        s, e = orig[i]
        prev_e = orig[i - 1][1] if i else -9.0
        next_s = orig[i + 1][0] if i + 1 < n else 1e9
        if s - prev_e >= 0.12:
            b = near(starts, s, lambda v: v >= prev_e - 0.02 and v < e)
            if b is not None:
                w["start"] = max(0.0, b)
        if next_s - e >= 0.12:
            b = near(ends, e, lambda v: v <= next_s + 0.02 and v > s)
            if b is not None:
                w["end"] = b
    for i, w in enumerate(words):
        if i and w["start"] < words[i - 1]["end"]:
            w["start"] = words[i - 1]["end"]
        w["end"] = max(w["end"], w["start"] + 0.02)


# ---------------------------------------------------------------------------
# SRT
# ---------------------------------------------------------------------------
def _ts(t: float) -> str:
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(caps: List[dict]) -> str:
    return "\n".join(f"{i}\n{_ts(c['start'])} --> {_ts(c['end'])}\n{c['text']}\n"
                     for i, c in enumerate(caps, 1))
