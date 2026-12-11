"""Pravljenje single-line titlova iz word-level timestampova + transliteracija srpskog."""
from __future__ import annotations

from typing import List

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
# Ruska/ukrajinska slova koja Whisper ponekad ubaci
_CYR2LAT.update({"Й": "J", "й": "j", "Ы": "I", "ы": "i", "Э": "E", "э": "e", "Ю": "Ju", "ю": "ju",
                 "Я": "Ja", "я": "ja", "Щ": "Šč", "щ": "šč", "Ь": "", "ь": "", "Ъ": "", "ъ": "",
                 "Ё": "Jo", "ё": "jo", "Ї": "Ji", "ї": "ji", "Є": "Je", "є": "je", "І": "I", "і": "i"})

_LAT2CYR_DI = {"Lj": "Љ", "LJ": "Љ", "lj": "љ", "Nj": "Њ", "NJ": "Њ", "nj": "њ",
               "Dž": "Џ", "DŽ": "Џ", "dž": "џ"}
_LAT2CYR = {v: k for k, v in _CYR2LAT.items() if len(v) == 1 and k in
            "АБВГДЂЕЖЗИЈКЛМНОПРСТЋУФХЦЧШабвгдђежзијклмнопрстћуфхцчш"}


def to_latin(text: str) -> str:
    return "".join(_CYR2LAT.get(ch, ch) for ch in text)


def to_cyrillic(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        two = text[i:i + 2]
        if two in _LAT2CYR_DI:
            out.append(_LAT2CYR_DI[two])
            i += 2
            continue
        out.append(_LAT2CYR.get(text[i], text[i]))
        i += 1
    return "".join(out)


def transliterate(text: str, script: str) -> str:
    if script == "latin":
        return to_latin(text)
    if script == "cyrillic":
        return to_cyrillic(to_latin(text))  # normalizuj pa prebaci
    return text


# ---------------------------------------------------------------------------
# Titlovi
# ---------------------------------------------------------------------------
_STRONG = (".", "?", "!", "…")
_WEAK = (",", ";", ":", "—", "–")


def _join(words: List[dict]) -> str:
    text = "".join(w["word"] for w in words).strip()
    return " ".join(text.split())


def build_single_line_captions(words: List[dict], max_chars: int = 42, max_duration: float = 6.0,
                               min_duration: float = 0.7, min_gap: float = 0.08,
                               pause_split: float = 0.6, uppercase: bool = False,
                               strip_end_period: bool = True) -> List[dict]:
    words = [w for w in words if w.get("word", "").strip()]
    if not words:
        return []

    groups: List[List[dict]] = []
    cur: List[dict] = []
    for i, w in enumerate(words):
        if cur:
            candidate = _join(cur + [w])
            prev = cur[-1]
            gap = w["start"] - prev["end"]
            too_long = len(candidate) > max_chars
            too_slow = (w["end"] - cur[0]["start"]) > max_duration
            paused = gap >= pause_split
            cur_text = _join(cur)
            # Prirodan prelom: posle tačke uvek, posle zareza ako je linija već poprilično puna
            natural = cur_text.endswith(_STRONG) or (
                cur_text.endswith(_WEAK) and len(cur_text) >= max_chars * 0.55)
            if too_long or too_slow or paused or natural:
                # Ako bi prelom ostavio samo jednu kratku reč, pokušaj da je prebaciš napred
                if too_long and len(cur) >= 3 and not natural:
                    # traži zadnji zarez u trenutnoj grupi da prelomi lepše
                    for k in range(len(cur) - 1, max(len(cur) - 4, 0), -1):
                        if cur[k - 1]["word"].strip().endswith(_WEAK + _STRONG):
                            groups.append(cur[:k])
                            cur = cur[k:]
                            break
                    if len(_join(cur + [w])) <= max_chars and (w["end"] - cur[0]["start"]) <= max_duration:
                        cur.append(w)
                        continue
                groups.append(cur)
                cur = []
        cur.append(w)
    if cur:
        groups.append(cur)

    groups = _rebalance(groups, max_chars)

    caps = []
    for g in groups:
        text = _join(g)
        if strip_end_period and text.endswith(".") and not text.endswith(".."):
            text = text[:-1]
        if uppercase:
            text = text.upper()
        caps.append({"start": float(g[0]["start"]), "end": float(g[-1]["end"]), "text": text})

    # Tajming: minimalno trajanje, bez preklapanja
    for i, c in enumerate(caps):
        nxt = caps[i + 1]["start"] if i + 1 < len(caps) else None
        if c["end"] - c["start"] < min_duration:
            c["end"] = c["start"] + min_duration
        if nxt is not None and c["end"] > nxt - min_gap:
            c["end"] = max(c["start"] + 0.2, nxt - min_gap)
        c["start"] = round(c["start"], 3)
        c["end"] = round(c["end"], 3)
    return [c for c in caps if c["text"]]


def _rebalance(groups: List[List[dict]], max_chars: int) -> List[List[dict]]:
    """Uklanja 'siročiće' (kratku liniju posle duge) - deli dve susedne linije ravnomernije,
    sa prednošću preloma posle zareza/tačke."""
    i = 0
    while i < len(groups) - 1:
        a, b = groups[i], groups[i + 1]
        ta, tb = _join(a), _join(b)
        gap = b[0]["start"] - a[-1]["end"]
        if len(tb) < max_chars * 0.4 and gap < 0.5 and not ta.endswith(_STRONG):
            words = a + b
            best, best_score = None, None
            for k in range(1, len(words)):
                la, lb = _join(words[:k]), _join(words[k:])
                if len(la) > max_chars or len(lb) > max_chars:
                    continue
                score = abs(len(la) - len(lb))
                if la.endswith(_STRONG + _WEAK):
                    score -= 15
                if best_score is None or score < best_score:
                    best, best_score = k, score
            if best is not None:
                groups[i], groups[i + 1] = words[:best], words[best:]
        i += 1
    return groups


def _ts(t: float) -> str:
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def to_srt(caps: List[dict]) -> str:
    return "\n".join(f"{i}\n{_ts(c['start'])} --> {_ts(c['end'])}\n{c['text']}\n"
                     for i, c in enumerate(caps, 1))
