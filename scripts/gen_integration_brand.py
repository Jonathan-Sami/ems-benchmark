#!/usr/bin/env python3
"""Erzeugt integration/ems_benchmark/brand/ (HA 2026.3+: Integration liefert
eigene Marken-Bilder mit, kein PR ans home-assistant/brands-Repo noetig).

Motiv = assets/logo/logo.svg (Dach-Polyline + drei Benchmark-Balken), auf
weisser abgerundeter Kachel wie im Add-on-Store. Dark-Varianten: heller
Motiv auf transparentem Grund — die Dark-Variante muss heller sein als die
helle (Pruefung: mittlere Helligkeit der nicht-transparenten Pixel).

Aufruf: .venv/bin/python scripts/gen_integration_brand.py  (cairosvg + Pillow)
"""
import os

import cairosvg
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "integration", "ems_benchmark", "brand")
os.makedirs(OUT, exist_ok=True)

NAVY, GREEN = "#0F172A", "#10B981"
# Dark: heller als die weisse Kachel der hellen Variante (Skill-Pruefung:
# mittlere Helligkeit der nicht-transparenten Pixel). Fast-weisser Motiv.
D_ROOF, D_BAR, D_GREEN = "#FFFFFF", "#F1F5F9", "#6EE7B7"

MOTIF = """
  <path d="M84 208 L256 72 L428 208" stroke="{roof}" stroke-width="30"
        stroke-linecap="round" stroke-linejoin="round" fill="none"/>
  <circle cx="84" cy="208" r="15" fill="{roof}"/>
  <circle cx="256" cy="72" r="15" fill="{roof}"/>
  <circle cx="428" cy="208" r="15" fill="{roof}"/>
  <rect x="132" y="336" width="66" height="96" rx="16" fill="{bar}"/>
  <rect x="223" y="288" width="66" height="144" rx="16" fill="{bar}"/>
  <rect x="314" y="240" width="66" height="192" rx="16" fill="{green}"/>
"""


def svg(tile: bool, roof: str, bar: str, green: str) -> str:
    bg = ('<rect width="512" height="512" rx="104" fill="#FFFFFF"/>'
          if tile else "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
            f'{bg}{MOTIF.format(roof=roof, bar=bar, green=green)}</svg>')


def render(name: str, size: int, content: str):
    path = os.path.join(OUT, name)
    cairosvg.svg2png(bytestring=content.encode(), write_to=path,
                     output_width=size, output_height=size)
    im = Image.open(path)
    assert im.size == (size, size), (name, im.size)
    print(f"{name:22s} {size}x{size} {os.path.getsize(path)} B")


light = svg(True, NAVY, NAVY, GREEN)
dark = svg(False, D_ROOF, D_BAR, D_GREEN)
for base in ("icon", "logo"):
    render(f"{base}.png", 128, light)
    render(f"{base}@2x.png", 256, light)
    render(f"dark_{base}.png", 128, dark)
    render(f"dark_{base}@2x.png", 256, dark)

# Selbstkontrolle wie im Skill: Dark muss im Mittel heller sein als Light
def brightness(path):
    im = Image.open(path).convert("RGBA")
    px = [p for p in im.getdata() if p[3] > 0]
    return sum(0.2126 * r + 0.7152 * g + 0.0722 * b for r, g, b, _ in px) / len(px)

lb, db = brightness(os.path.join(OUT, "icon.png")), brightness(os.path.join(OUT, "dark_icon.png"))
print(f"Mittlere Helligkeit: hell {lb:.0f}, dunkel {db:.0f} "
      + ("(ok)" if db > lb else "(FEHLER: dark nicht heller!)"))
