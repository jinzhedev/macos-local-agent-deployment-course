from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from local_secretary.contracts import ApprovalDecision, BriefItem, Citation, TranscriptSegment
from local_secretary.transcription import TranscriptionService


def test_transcript_requires_increasing_time() -> None:
    with pytest.raises(ValidationError):
        TranscriptSegment(start_seconds=4, end_seconds=3, text="错误")


def test_brief_item_requires_citation() -> None:
    with pytest.raises(ValidationError):
        BriefItem(item_id="item-1", category="work", title="标题", summary="事实", citations=[])


def test_approval_key_has_minimum_length() -> None:
    with pytest.raises(ValidationError):
        ApprovalDecision(decision="approve", idempotency_key="short")


def test_sidecar_transcription_preserves_timestamps(tmp_path: Path) -> None:
    audio = tmp_path / "demo.wav"
    audio.write_bytes(b"RIFF")
    audio.with_suffix(".segments.json").write_text(
        json.dumps(
            [
                {"start_seconds": 0, "end_seconds": 2.5, "speaker": "A", "text": "决定：测试"},
                {"start_seconds": 2.5, "end_seconds": 5, "speaker": "B", "text": "承诺：交付"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    result = TranscriptionService().transcribe(audio)
    assert result.provider == "sidecar"
    assert result.segments[1].start_seconds == 2.5


def test_mlx_provider_missing_binary_reports_actionable_error(tmp_path: Path, monkeypatch) -> None:
    audio = tmp_path / "demo.wav"
    audio.write_bytes(b"RIFF")

    def missing(*args, **kwargs):
        del args, kwargs
        raise FileNotFoundError

    monkeypatch.setattr("subprocess.run", missing)
    with pytest.raises(RuntimeError, match="mlx_whisper is not installed"):
        TranscriptionService().transcribe(audio, "mlx-whisper")


def test_citation_accepts_file_locator() -> None:
    citation = Citation(source_id="s", title="本地文件", locator="file:///tmp/a.md", quote="证据")
    assert citation.locator.startswith("file:")
