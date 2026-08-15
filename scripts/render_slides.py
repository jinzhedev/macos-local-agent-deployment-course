from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).parents[1]
BUILD = ROOT / "build" / "slides"
EPISODE_00_PPT = (
    ROOT
    / "episodes/episode-00-local-model-deployment/ppt"
    / "episode-00-macOS私有Agent稳定运行-学员版.pptx"
)
DECKS = {
    EPISODE_00_PPT: ROOT
    / "episodes/episode-00-local-model-deployment/recording/slides-contact-sheet.png",
}


def main() -> None:
    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir(parents=True)
    for deck, contact_sheet in DECKS.items():
        deck_dir = BUILD / deck.stem
        deck_dir.mkdir(parents=True)
        subprocess.run(
            ["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(deck_dir), str(deck)],
            check=True,
            capture_output=True,
            text=True,
        )
        pdf_path = deck_dir / f"{deck.stem}.pdf"
        subprocess.run(
            ["pdftoppm", "-png", "-r", "72", str(pdf_path), str(deck_dir / "slide")],
            check=True,
            capture_output=True,
        )
        pages = sorted(deck_dir.glob("slide-*.png"))
        if not pages:
            raise RuntimeError(f"no pages rendered for {deck}")
        make_contact_sheet(pages, contact_sheet)
        print(f"rendered {deck.relative_to(ROOT)}: {len(pages)} pages")


def make_contact_sheet(pages: list[Path], target: Path) -> None:
    columns = 4
    thumb_w, thumb_h = 320, 180
    rows = (len(pages) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * thumb_w, rows * thumb_h), "white")
    draw = ImageDraw.Draw(sheet)
    for index, page in enumerate(pages):
        image = Image.open(page).convert("RGB")
        image.thumbnail((thumb_w, thumb_h))
        x = (index % columns) * thumb_w
        y = (index // columns) * thumb_h
        sheet.paste(image, (x, y))
        draw.rectangle((x, y, x + thumb_w - 1, y + thumb_h - 1), outline=(190, 220, 234))
        draw.text((x + 5, y + 5), f"{index + 1:02d}", fill=(13, 80, 112))
    target.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(target, optimize=True)


if __name__ == "__main__":
    main()
