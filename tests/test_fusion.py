"""Spajanje dva transkripta: python tests/test_fusion.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
import fusion  # noqa: E402


def words(text, p=0.9):
    return [{"start": i, "end": i + 0.5, "word": " " + (w.split("|")[0]), "p": float(w.split("|")[1]) if "|" in w else p}
            for i, w in enumerate(text.split())]


def run(a, *rest):
    out, n = fusion.fuse(words(a), [words(r) for r in rest])
    return "".join(w["word"] for w in out).strip(), n


def test_fuse():
    assert run("Idemo u Beograd.", "idemo u beograd", "Idemo u Beograd") == ("Idemo u Beograd.", 0)
    assert run("Идемо у град.", "idemo u grad", "idemo u grad") == ("Идемо у град.", 0)     # pismo nije razlika
    a = "Reklamiram povredu poslanika, dakle."
    assert run(a, "Reklamiram povredu poslovnika dakle", "reklamiram povredu poslovnika dakle") == \
        ("Reklamiram povredu poslovnika, dakle.", 1)                                        # 2 prema 1, zarez ostaje
    assert run(a, "Reklamiram povredu poslovnika dakle", "reklamiram povredu poslanika dakle")[1] == 0
    assert run("on ide", "on sada ide", "on ide")[0] == "on ide"                            # jedan glas ne dodaje reč
    assert run("on ide", "on sada ide", "on sada ide")[0] == "on sada ide"
    assert run("Kraj je ovo. Dalje", "Kraj je Dalje", "kraj je dalje")[0] == "Kraj je. Dalje"
    assert fusion.fuse([], [words("a b"), words("a c")]) == ([], 0)
    out, _ = fusion.fuse(words("a b c d"), [words("a x b c"), words("a x b c")])
    assert all(p["end"] <= q["start"] for p, q in zip(out, out[1:]))                        # vremena rastu


if __name__ == "__main__":
    test_fuse()
    print("OK test_fuse")
