"""
Glasanje više transkripata istog govora, reč po reč (postupak ROVER, NIST 1997).

Osnova je prvi model: od njega su vremena i interpunkcija. Glas vredi koliko je model siguran u reč.
Reč koju osnova nema dodaje se samo kad je čuje više od polovine modela. Izmereno na podkastima i snimcima
iz Skupštine koje nijedan model nije video (vidi README); težine su namerno jednake.
"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

from captions import to_latin

GAMMA = 0.5         # koliko sigurnost modela utiče na glas
P_NULL = 0.6        # sigurnost pripisana odsustvu reči


def key(word: str) -> str:
    return re.sub(r"[\W_]", "", to_latin(word).lower())


def align(a: List[str], b: List[str]) -> List[Tuple[int, int]]:
    """Najkraće poravnanje; -1 znači da u drugom nizu nema para."""
    n, m = len(a), len(b)
    d = [[i + j if not i or not j else 0 for j in range(m + 1)] for i in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
    out, i, j = [], n, m
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            i, j = i - 1, j - 1
            out.append((i, j))
        elif i and d[i][j] == d[i - 1][j] + 1:
            i -= 1
            out.append((i, -1))
        else:
            j -= 1
            out.append((-1, j))
    return out[::-1]


def _dress(new: str, old: str, sentence_start: bool) -> str:
    """Slova iz nove reči, razmak i interpunkcija iz stare."""
    core = re.sub(r"^\W+|\W+$", "", new)
    pre, post = re.match(r"^\W*", old).group(), re.search(r"\W*$", old).group()
    if sentence_start and core:
        core = core[0].upper() + core[1:]
    return pre + core + post


def fuse(first: List[dict], others: List[List[dict]]) -> Tuple[List[dict], int]:
    """Vraća (reči, broj promena). Reči: {"start","end","word","p"}, po vremenu. "seg" se nasleđuje od osnove."""
    base = [key(w["word"]) for w in first]
    votes: List[Dict[str, float]] = [{k: w["p"] ** GAMMA} for k, w in zip(base, first)]
    best: List[Dict[str, dict]] = [{} for _ in first]                   # najsigurniji zapis svake ponuđene reči
    extra: List[Dict[tuple, list]] = [{} for _ in range(len(first) + 1)]  # umetnuti nizovi reči: [glas, reči]
    for h in others:
        keys = [key(w["word"]) for w in h]
        run: List[dict] = []
        for i, j in align(base, keys) + [(len(first), -1)]:
            if i < 0:
                run.append(h[j])
                continue
            if run:
                e = extra[i].setdefault(tuple(key(w["word"]) for w in run), [0.0, run])
                e[0] += (sum(w["p"] for w in run) / len(run)) ** GAMMA
                run = []
            if i < len(first):
                k = keys[j] if j >= 0 else ""
                votes[i][k] = votes[i].get(k, 0.0) + (h[j]["p"] if j >= 0 else P_NULL) ** GAMMA
                if j >= 0 and h[j]["p"] > best[i].get(k, {"p": -1})["p"]:
                    best[i][k] = h[j]
    out: List[dict] = []
    changed = 0
    need = (len(others) + 1) / 2
    for i in range(len(first) + 1):
        near = first[min(i, len(first) - 1)] if first else {}
        for v, run in extra[i].values():
            if v > need:
                changed += 1
                lo = out[-1]["end"] if out else 0.0
                hi = first[i]["start"] if i < len(first) else float("inf")
                for w in run:                           # vremena ne smeju da pređu preko susednih reči
                    st = min(max(w["start"], lo), hi)
                    lo = min(max(w["end"], st), hi)
                    out.append({**near, **w, "start": st, "end": lo})
        if i == len(first):
            break
        w = first[i]
        win = max(votes[i], key=lambda k: (votes[i][k], k == base[i]))
        if win != base[i] and base[i]:
            changed += 1
            if not win:
                end = re.search(r"[.?!…]+$", w["word"].strip())
                if end and out and out[-1]["word"].strip()[-1:].isalnum():
                    out[-1] = {**out[-1], "word": out[-1]["word"].rstrip() + end.group()}
                continue
            start = not out or out[-1]["word"].strip()[-1:] in ".?!…"
            w = {**w, "word": _dress(best[i][win]["word"], w["word"], start), "p": best[i][win]["p"]}
        out.append(w)
    return out, changed
