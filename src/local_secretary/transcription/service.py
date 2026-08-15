from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

from local_secretary.contracts import TranscriptSegment


@dataclass(frozen=True)
class TranscriptionResult:
    audio_path: Path
    provider: str
    segments: list[TranscriptSegment]


class TranscriptionService:
    def transcribe(self, audio_path: Path, provider: str = "sidecar") -> TranscriptionResult:
        if not audio_path.is_file():
            raise FileNotFoundError(audio_path)
        if provider == "sidecar":
            segments = self._read_sidecar(audio_path)
        elif provider == "mlx-whisper":
            segments = self._run_mlx_whisper(audio_path)
        else:
            raise ValueError(f"unsupported transcription provider: {provider}")
        return TranscriptionResult(audio_path=audio_path, provider=provider, segments=segments)

    def _read_sidecar(self, audio_path: Path) -> list[TranscriptSegment]:
        json_path = audio_path.with_suffix(".segments.json")
        text_path = audio_path.with_suffix(".txt")
        if json_path.is_file():
            payload = json.loads(json_path.read_text(encoding="utf-8"))
            return [TranscriptSegment.model_validate(item) for item in payload]
        if text_path.is_file():
            lines = [line.strip() for line in text_path.read_text(encoding="utf-8").splitlines()]
            return [
                TranscriptSegment(
                    start_seconds=index * 5.0,
                    end_seconds=(index + 1) * 5.0,
                    text=line,
                )
                for index, line in enumerate(line for line in lines if line)
            ]
        raise FileNotFoundError(
            f"sidecar transcript not found: expected {json_path.name} or {text_path.name}"
        )

    def _run_mlx_whisper(self, audio_path: Path) -> list[TranscriptSegment]:
        command = [
            "mlx_whisper",
            str(audio_path),
            "--output-format",
            "json",
            "--word-timestamps",
            "True",
        ]
        try:
            completed = subprocess.run(
                command,
                check=True,
                capture_output=True,
                text=True,
                timeout=600,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(
                "mlx_whisper is not installed; use the sidecar provider or install it separately"
            ) from exc
        payload = json.loads(completed.stdout)
        return [
            TranscriptSegment(
                start_seconds=float(segment["start"]),
                end_seconds=float(segment["end"]),
                text=segment["text"].strip(),
            )
            for segment in payload.get("segments", [])
            if segment.get("text", "").strip()
        ]
