"""Genera el icono de Ilahi: dos corcheas doradas sobre una teja oscura teal.

Dibuja a 4× y reduce con LANCZOS para bordes limpios (Pillow no antialiasa el
trazo). Produce ``assets/ilahi.png`` (1024, para la ventana en Linux y el
lanzador .desktop) y ``assets/ilahi.ico`` (multitamaño, para Windows).

Regenerar:  python tools/make_ilahi_icon.py
"""

from __future__ import annotations
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SS = 4          # supersampling
OUT = 1024
S = OUT * SS

# Paleta de la app (oro cálido + teal sobre casi-negro).
GOLD_HI = (232, 208, 150)   # brillo del degradado dorado
GOLD_LO = (176, 140, 86)    # sombra del degradado dorado
TEAL = (126, 184, 164)

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def _sc(v: float) -> float:
    return v * S / 1024.0


def _vgrad(size: int, top: tuple, bot: tuple) -> Image.Image:
    """Degradado vertical top→bottom como imagen cuadrada."""
    strip = Image.new("RGB", (1, size))
    for y in range(size):
        t = y / (size - 1)
        strip.putpixel((0, y), tuple(int(top[i] * (1 - t) + bot[i] * t)
                                     for i in range(3)))
    return strip.resize((size, size))


def _tile() -> Image.Image:
    """Fondo: teja con degradado oscuro y un resplandor teal difuso."""
    img = _vgrad(S, (19, 34, 30), (9, 10, 11)).convert("RGBA")
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse(
        [S * 0.18, S * 0.10, S * 0.84, S * 0.72], fill=TEAL + (75,))
    glow = glow.filter(ImageFilter.GaussianBlur(S * 0.075))
    return Image.alpha_composite(img, glow)


def _note_mask() -> Image.Image:
    """Máscara (L) de dos corcheas unidas por una barra (beam)."""
    mask = Image.new("L", (S, S), 0)
    draw = ImageDraw.Draw(mask)
    for cx, cy in [(_sc(360), _sc(700)), (_sc(660), _sc(650))]:
        draw.ellipse([cx - _sc(132), cy - _sc(102),
                      cx + _sc(132), cy + _sc(102)], fill=255)
    lx, rx = _sc(360) + _sc(120), _sc(660) + _sc(120)
    draw.rounded_rectangle([lx - _sc(19), _sc(360), lx + _sc(19), _sc(700)],
                           radius=_sc(19), fill=255)
    draw.rounded_rectangle([rx - _sc(19), _sc(310), rx + _sc(19), _sc(650)],
                           radius=_sc(19), fill=255)
    draw.polygon([(lx - _sc(19), _sc(360)), (rx + _sc(19), _sc(310)),
                  (rx + _sc(19), _sc(310) + _sc(78)),
                  (lx - _sc(19), _sc(360) + _sc(78))], fill=255)
    return mask


def render() -> Image.Image:
    """Compone el icono final a ``OUT``×``OUT`` (RGBA con esquinas redondeadas)."""
    img = _tile()
    note_mask = _note_mask()

    # Sombra suave del trazo, desplazada.
    shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    shadow.putalpha(note_mask.point(lambda a: int(a * 0.5)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(_sc(16)))
    offset = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    offset.paste(shadow, (int(_sc(5)), int(_sc(13))))
    img = Image.alpha_composite(img, offset)

    # Corcheas con degradado dorado metálico.
    gold = _vgrad(S, GOLD_HI, GOLD_LO).convert("RGBA")
    note = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    note.paste(gold, (0, 0), note_mask)
    img = Image.alpha_composite(img, note)

    # Esquinas redondeadas (squircle) y reducción antialias.
    corner = Image.new("L", (S, S), 0)
    ImageDraw.Draw(corner).rounded_rectangle(
        [0, 0, S - 1, S - 1], radius=int(S * 0.225), fill=255)
    img.putalpha(corner)
    return img.resize((OUT, OUT), Image.LANCZOS)


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    icon = render()
    icon.save(ASSETS / "ilahi.png")
    icon.save(ASSETS / "ilahi.ico",
              sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Escrito {ASSETS/'ilahi.png'} y {ASSETS/'ilahi.ico'}")


if __name__ == "__main__":
    main()
