"""Pokretanje: backend\\.venv\\Scripts\\python.exe tests\\test_captions.py"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
from captions import PRESETS, build_captions, fps_fraction, refine, to_cyrillic, to_latin, to_srt, transliterate  # noqa: E402

TEXT = ("Dobar dan, dobro došli u novu emisiju. Danas je sa nama gost koji je prošle godine otvorio svoju firmu, "
        "a pre toga je radio u inostranstvu. Kako ste? Hvala, odlično sam. Recite nam kako je sve počelo i šta je "
        "bilo najteže na početku kada niste imali ni ljude ni novac").split()


def words(seed=1, start=0.0):
    r, t, out = random.Random(seed), start, []
    for w in TEXT:
        d = 0.08 + 0.055 * len(w)
        out.append({"start": t, "end": t + d, "word": " " + w})
        t += d + (r.uniform(0.5, 1.4) if w[-1] in ".?" else r.uniform(0, 0.08))
    return out


def test_rules():
    for name, p in PRESETS.items():
        for fps in (23.976, 25, 29.97, 50, 59.94):
            for seed in range(5):
                W = words(seed, 3600.0)
                caps, f = build_captions(W, p, fps), fps_fraction(fps)
                assert " ".join(c["text"] for c in caps).split() and len(caps) > 3
                said = [w["word"].strip().strip(".,?").lower() for w in W]
                got = [w.strip(".,?").lower() for c in caps for w in c["text"].split()]
                assert said == got, (name, "izgubljena reč")
                for i, c in enumerate(caps):
                    lines = c["text"].split("\n")
                    assert len(lines) <= p["lines"]
                    assert all(len(x) <= p["max"] or " " not in x for x in lines), (name, lines)
                    assert c["end"] > c["start"]
                    if i:                               # tačan razmak u frejmovima, bez preklapanja
                        a, b = (int(caps[i - 1]["end"] * float(f) + 1e-6), int(c["start"] * float(f) + 1e-6))
                        assert b - a >= p["gap"], (name, fps, a, b)


def test_edges():
    assert build_captions([], {}) == []
    assert build_captions([{"start": 1, "end": 1.2, "word": " Da."}], PRESETS["mine"], 25)[0]["text"] == "DA"
    c = build_captions([{"start": 1, "end": 1.2, "word": " Da."}], PRESETS["mine"], 25, end_limit=2.0)[0]
    assert c["end"] <= 2.04                             # ne visi preko Out tačke
    long = build_captions([{"start": 0, "end": 1, "word": "x" * 60}, {"start": 1, "end": 2, "word": " da"}], PRESETS["story"], 25)
    assert len(long) == 2
    c = build_captions([{"start": 0, "end": .5, "word": " COVID"}, {"start": .5, "end": .8, "word": "-19"}], PRESETS["premiere"], 25)
    assert c[0]["text"] == "COVID-19"
    assert to_srt([{"start": 3661.5, "end": 3662, "text": "a\nb"}]) == "1\n01:01:01,500 --> 01:01:02,000\na\nb\n"
    w = [{"start": 1.0, "end": 1.5}, {"start": 3.0, "end": 3.4}]
    refine(w, [[0.9, 1.6], [2.85, 3.5]])
    assert w == [{"start": 0.9, "end": 1.6}, {"start": 2.85, "end": 3.5}]


def test_script():
    assert to_latin("Љубав, ЉУБАВ и Џеп; чађ") == "Ljubav, LJUBAV i Džep; čađ"
    assert to_cyrillic("Ljubav, njegova džezva, čađ") == "Љубав, његова џезва, чађ"
    assert to_cyrillic("injekcija konjugacija nadživeti") == "инјекција конјугација надживети"
    assert transliterate(" YouTube www.a.rs", "cyrillic") == " YouTube www.a.rs"
    s = "Đorđe žuri ka Ćupriji šumom"
    assert to_latin(to_cyrillic(s)) == s


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f()
            print("OK", k)
