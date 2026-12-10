#!/usr/bin/env python3
"""Génère les icônes Android (lanceur + écran de démarrage) à partir de branding/logo.svg.

Usage : python generer_icones.py [dossier res Android]
Par défaut : app/android/app/src/main/res (après `npx cap add android`).
Nécessite : pip install cairosvg pillow
"""
import io
import re
import sys
from pathlib import Path

import cairosvg
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SVG = (ROOT / "branding" / "logo.svg").read_text(encoding="utf-8")
FOND = "#1a1e23"
LEGACY = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
FOREGROUND = {"mdpi": 108, "hdpi": 162, "xhdpi": 216, "xxhdpi": 324, "xxxhdpi": 432}


def rendre(svg: str, taille: int) -> Image.Image:
    data = cairosvg.svg2png(bytestring=svg.encode(), output_width=taille, output_height=taille)
    return Image.open(io.BytesIO(data)).convert("RGBA")


def rond(img: Image.Image) -> Image.Image:
    masque = Image.new("L", img.size, 0)
    ImageDraw.Draw(masque).ellipse((0, 0, img.size[0] - 1, img.size[1] - 1), fill=255)
    out = Image.new("RGBA", img.size, (0, 0, 0, 0))
    out.paste(img, mask=masque)
    return out


def main() -> None:
    res = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "app/android/app/src/main/res"
    if not res.exists():
        sys.exit(f"Dossier introuvable : {res} (lancez d'abord `npx cap add android`)")
    # Premier plan adaptatif = pictogramme seul, avec marge pour la zone de sécurité
    glyphe = re.sub(r"<rect[^>]*/>", "", SVG, count=1).replace('viewBox="0 0 512 512"', 'viewBox="-40 -40 592 592"')

    for d, t in LEGACY.items():
        dossier = res / f"mipmap-{d}"
        dossier.mkdir(parents=True, exist_ok=True)
        plein = rendre(SVG, t)
        plein.save(dossier / "ic_launcher.png")
        rond(plein).save(dossier / "ic_launcher_round.png")
    for d, t in FOREGROUND.items():
        dossier = res / f"mipmap-{d}"
        dossier.mkdir(parents=True, exist_ok=True)
        rendre(glyphe, t).save(dossier / "ic_launcher_foreground.png")

    values = res / "values"
    values.mkdir(exist_ok=True)
    (values / "ic_launcher_background.xml").write_text(
        f'<?xml version="1.0" encoding="utf-8"?>\n<resources>\n    '
        f'<color name="ic_launcher_background">{FOND}</color>\n</resources>\n', encoding="utf-8")

    for splash in res.glob("drawable*/splash.png"):
        w, h = Image.open(splash).size
        toile = Image.new("RGBA", (w, h), FOND)
        c = int(min(w, h) * 0.42)
        toile.paste(rendre(SVG, c), ((w - c) // 2, (h - c) // 2))
        toile.convert("RGB").save(splash)
    print("Icônes Secretary IA générées dans", res)


if __name__ == "__main__":
    main()
