#!/usr/bin/env python3
"""Code QR de téléchargement de Secretary IA (logo au centre, anthracite et cuivre).

Usage : python generer_qr.py PROPRIETAIRE/DEPOT [sortie.png]
Le QR pointe vers la dernière version publiée : lien stable, à imprimer une seule fois.
Nécessite : pip install "qrcode[pil]" pillow
"""
import sys
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FOND, CUIVRE = "#1a1e23", "#d98b4a"
POLICES = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
           "/System/Library/Fonts/Helvetica.ttc", "C:/Windows/Fonts/arialbd.ttf"]


def police(taille: int):
    for p in POLICES:
        try:
            return ImageFont.truetype(p, taille)
        except OSError:
            continue
    return ImageFont.load_default()


def centre(draw, texte, y, f, fill, largeur):
    x0, _, x1, _ = draw.textbbox((0, 0), texte, font=f)
    draw.text(((largeur - (x1 - x0)) // 2, y), texte, font=f, fill=fill)


def main() -> None:
    if len(sys.argv) < 2 or "/" not in sys.argv[1]:
        sys.exit("Usage : python generer_qr.py PROPRIETAIRE/DEPOT [sortie.png]")
    repo = sys.argv[1]
    sortie = sys.argv[2] if len(sys.argv) > 2 else "qr-telechargement.png"
    url = f"https://github.com/{repo}/releases/latest/download/secretary-ia.apk"

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=14, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    code = qr.make_image(fill_color=FOND, back_color="white").convert("RGB")
    n = code.size[0]

    # Logo au centre (niveau de correction H : ~30 % du code peut être masqué)
    taille = n * 22 // 100
    logo = Image.open(ROOT / "branding" / "logo-512.png").convert("RGBA").resize((taille, taille), Image.LANCZOS)
    marge = taille // 10
    plaque = Image.new("RGBA", (taille + 2 * marge,) * 2, (0, 0, 0, 0))
    ImageDraw.Draw(plaque).rounded_rectangle((0, 0, plaque.size[0] - 1, plaque.size[1] - 1),
                                             radius=taille // 4, fill="white")
    plaque.paste(logo, (marge, marge), logo)
    code.paste(plaque, ((n - plaque.size[0]) // 2, (n - plaque.size[1]) // 2), plaque)

    # Carte : fond anthracite, titre, code sur plaque blanche, consigne
    pad = 48
    W, H = n + 2 * pad, n + 2 * pad + 210
    carte = Image.new("RGB", (W, H), FOND)
    d = ImageDraw.Draw(carte)
    centre(d, "Secretary IA", 36, police(58), "white", W)
    centre(d, "Votre secrétaire personnelle intelligente", 112, police(22), CUIVRE, W)
    d.rounded_rectangle((pad - 16, 160, W - pad + 16, 160 + n + 32), radius=28, fill="white")
    carte.paste(code, (pad, 176))
    centre(d, "Scannez pour télécharger l'application", 176 + n + 44, police(26), "white", W)
    carte.save(sortie)
    print(f"QR enregistré : {sortie}\nLien : {url}")


if __name__ == "__main__":
    main()
