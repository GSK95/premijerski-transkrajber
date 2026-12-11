"""Ikonica aplikacije (tray + .ico za exe/installer)."""
from PIL import Image, ImageDraw


def _draw(color, k: int) -> Image.Image:
    """Crta na mreži 64x64 pomnoženoj sa k (oštro na svakoj veličini)."""
    s = lambda *v: tuple(int(x * k) for x in v)  # noqa: E731
    img = Image.new("RGBA", s(64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle(s(2, 2, 62, 62), radius=14 * k, fill=(32, 40, 58, 255))
    x = 9
    for h in (14, 26, 40, 22, 34, 18, 10):          # talasni oblik
        d.rounded_rectangle(s(x, 32 - h / 2, x + 4, 32 + h / 2), radius=2 * k, fill=(120, 170, 255, 255))
        x += 7
    d.rounded_rectangle(s(12, 50, 40, 54), radius=2 * k, fill=(235, 235, 235, 255))   # linija titla
    d.ellipse(s(40, 40, 62, 62), fill=(32, 40, 58, 255))                              # status tačka
    d.ellipse(s(43, 43, 59, 59), fill=tuple(color) + (255,))
    return img


def make_icon(color, size: int = 64) -> Image.Image:
    return _draw(color, 4).resize((size, size), Image.LANCZOS)


def save_ico(path, color=(60, 200, 100)) -> None:
    _draw(color, 4).save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
