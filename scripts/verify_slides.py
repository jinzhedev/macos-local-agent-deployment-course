from __future__ import annotations

import zipfile
from pathlib import Path

from pptx import Presentation

ROOT = Path(__file__).parents[1]
EXPECTED = {
    ROOT
    / "episodes/episode-00-local-model-deployment/ppt"
    / "episode-00-macOS私有Agent稳定运行-学员版.pptx": 20,
}


def main() -> None:
    for path, expected_slides in EXPECTED.items():
        verify_deck(path, expected_slides, "Wang Hao")
        print(f"verified {_display_path(path)}: {expected_slides} slides")


def _display_path(path: Path) -> Path:
    return path.relative_to(ROOT)


def verify_deck(path: Path, expected_slides: int, expected_author: str | None) -> None:
    if not path.is_file():
        raise FileNotFoundError(path)
    with zipfile.ZipFile(path) as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"corrupt PPTX member: {bad}")
        slide_xml = [
            name
            for name in archive.namelist()
            if name.startswith("ppt/slides/slide") and name.endswith(".xml")
        ]
        if len(slide_xml) != expected_slides:
            raise RuntimeError(f"XML slide count {len(slide_xml)} != {expected_slides}: {path}")
    presentation = Presentation(path)
    if len(presentation.slides) != expected_slides:
        raise RuntimeError(f"slide count mismatch: {path}")
    if expected_author is not None and presentation.core_properties.author != expected_author:
        raise RuntimeError(f"unexpected author: {presentation.core_properties.author}")
    if (
        expected_author is not None
        and presentation.core_properties.last_modified_by != expected_author
    ):
        raise RuntimeError(
            f"unexpected last modified by: {presentation.core_properties.last_modified_by}"
        )
    for slide_index, slide in enumerate(presentation.slides, start=1):
        texts = [
            shape.text.strip()
            for shape in slide.shapes
            if hasattr(shape, "text_frame") and shape.text.strip()
        ]
        if not texts:
            raise RuntimeError(f"slide {slide_index} has no text: {path}")
        for shape in slide.shapes:
            if shape.left < 0 or shape.top < 0:
                raise RuntimeError(f"negative shape position on slide {slide_index}: {path}")
            if shape.left + shape.width > presentation.slide_width + 1000:
                raise RuntimeError(f"horizontal overflow on slide {slide_index}: {path}")
            if shape.top + shape.height > presentation.slide_height + 1000:
                raise RuntimeError(f"vertical overflow on slide {slide_index}: {path}")


if __name__ == "__main__":
    main()
