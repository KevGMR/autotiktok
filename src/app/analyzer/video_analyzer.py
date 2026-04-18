from __future__ import annotations

from pathlib import Path
import re
from typing import Any

from yt_dlp import YoutubeDL

try:
    import whisper
except ImportError:  # pragma: no cover
    whisper = None


class VideoAnalyzer:
    def __init__(
        self,
        download_dir: Path,
        model_name: str = "base",
        enable_transcription: bool = True,
    ):
        self.download_dir = download_dir
        self.download_dir.mkdir(parents=True, exist_ok=True)
        self.model_name = model_name
        self.enable_transcription = enable_transcription
        self.model = self._load_model() if self.enable_transcription else None

    def analyze(
        self,
        post_url: str,
        description: str,
        comments: list[str],
    ) -> tuple[str, list[str], str]:
        transcript = ""
        if self.enable_transcription:
            try:
                video_path = self._download_video(post_url)
                transcript = self._transcribe(video_path)
            except (OSError, ValueError, RuntimeError):
                transcript = ""

        product_name = self._extract_product_name(description)

        keypoints = self._keypoints_from_text(
            transcript,
            description,
            comments,
        )
        return transcript, keypoints, product_name

    @staticmethod
    def _extract_product_name(description: str) -> str:
        if not description:
            return ""

        match = re.search(
            r"product:\s*(.*?)([.-])",
            description,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if not match:
            return ""

        product_name = match.group(1).strip()
        return product_name

    def _load_model(self) -> Any | None:
        if whisper is None:
            return None
        return whisper.load_model(self.model_name)

    def _download_video(self, post_url: str) -> Path:
        output_template = str(self.download_dir / "%(id)s.%(ext)s")
        opts = {
            "outtmpl": output_template,
            "quiet": True,
            "no_warnings": True,
            "format": "mp4/best",
        }
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(post_url, download=True)
            downloaded = ydl.prepare_filename(info)
            return Path(downloaded)

    def _transcribe(self, file_path: Path) -> str:
        if self.model is None:
            return ""
        result = self.model.transcribe(str(file_path))
        text = result.get("text", "")
        return text.strip()

    def _keypoints_from_text(
        self,
        transcript: str,
        description: str,
        comments: list[str],
    ) -> list[str]:
        combined = "\n".join([
            f"Description: {description}" if description else "",
            f"Transcript: {transcript}" if transcript else "",
            "Comments:",
            *comments,
        ]).strip()

        if not combined:
            return ["No usable text was extracted from this post."]

        sentence_candidates = combined.replace("\n", ". ").split(".")
        sentences = [
            item.strip()
            for item in sentence_candidates
            if item.strip()
        ]
        if not sentences:
            return ["No key points could be generated."]

        keypoints: list[str] = []
        for sentence in sentences[:7]:
            cleaned = sentence.strip(" -•")
            if cleaned and cleaned not in keypoints:
                keypoints.append(cleaned)
            if len(keypoints) >= 5:
                break

        return keypoints or ["No key points could be generated."]
