"""Генерарует Android-иконки приложения из app.ico проекта."""
from pathlib import Path

from PIL import Image

root = Path(__file__).resolve().parent
source = Image.open(root.parent / "app.ico").convert("RGBA")

SIZES = {
    "mdpi": 48,
    "hdpi": 72,
    "xhdpi": 96,
    "xxhdpi": 144,
    "xxxhdpi": 192,
}

for density, size in SIZES.items():
    folder = root / "res" / f"mipmap-{density}"
    folder.mkdir(parents=True, exist_ok=True)
    icon = source.resize((size, size), Image.LANCZOS)
    icon.save(folder / "ic_launcher.png")
    icon.save(folder / "ic_launcher_round.png")
    print(density, size)
