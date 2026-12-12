from __future__ import annotations

import asyncio
import io
import struct
import wave
from collections import deque
from threading import Lock
from time import monotonic

import httpx
from fastapi import Request
from starlette.requests import ClientDisconnect

from medical_desert.application.errors import ApplicationError
from medical_desert.application.planner_assistant import VoiceLanguage
from medical_desert.domain.models import APIModel, ErrorCode

SAMPLE_RATE = 16_000
MAX_SECONDS = 60
MAX_AUDIO_BYTES = SAMPLE_RATE * MAX_SECONDS * 2 + 4096
MAX_QUESTION_BYTES = 12_000
TRANSCRIPTION_MODEL = "gpt-transcribe"
TRANSCRIPTION_URL = "https://api.openai.com/v1/audio/transcriptions"


class Transcript(APIModel):
    transcript: str


class RequestBudget:
    """Bound per-client and process-wide requests over a sliding minute."""

    def __init__(self, per_client: int, total: int) -> None:
        self.per_client = per_client
        self.total = total
        self.hits: deque[tuple[float, str]] = deque()
        self.lock = Lock()

    def admit(self, client: str, now: float) -> bool:
        with self.lock:
            while self.hits and self.hits[0][0] <= now - 60:
                self.hits.popleft()
            if len(self.hits) >= self.total:
                return False
            if sum(address == client for _, address in self.hits) >= self.per_client:
                return False
            self.hits.append((now, client))
            return True

    def require_request(self, request: Request) -> None:
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise ApplicationError(
                ErrorCode.FORBIDDEN, "Open the CareAxiom planner to submit this request.",
                "Retry from the CareAxiom planner.", status_code=403,
            )
        peer = request.client.host if request.client else "unknown"
        if not self.admit(peer, monotonic()):
            raise ApplicationError(
                ErrorCode.VALIDATION_ERROR, "Too many planner requests.",
                "Wait a minute and retry.", status_code=429,
            )


def invalid_audio() -> ApplicationError:
    return ApplicationError(
        ErrorCode.VALIDATION_ERROR,
        "Use a mono, 16 kHz PCM WAV recording between one quarter second and one minute.",
        "Record or select another voice note.", status_code=422,
    )


async def read_bounded_body(request: Request, maximum: int) -> bytes:
    length = request.headers.get("content-length")

    def too_large() -> ApplicationError:
        return ApplicationError(
            ErrorCode.VALIDATION_ERROR, "The request exceeds the upload limit.",
            "Send a shorter recording or question.", status_code=413,
        )

    if length and (not length.isascii() or not length.isdecimal() or len(length) > 12):
        raise too_large()
    if length and int(length) > maximum:
        raise too_large()

    body = bytearray()
    try:
        async with asyncio.timeout(10):
            async for chunk in request.stream():
                if len(body) + len(chunk) > maximum:
                    raise too_large()
                body.extend(chunk)
    except (TimeoutError, ClientDisconnect):
        raise ApplicationError(
            ErrorCode.VALIDATION_ERROR, "The upload was interrupted.",
            "Reconnect and retry.", status_code=408,
        ) from None
    return bytes(body)


def validate_audio(audio: bytes) -> None:
    if audio[:4] != b"RIFF" or int.from_bytes(audio[4:8], "little") != len(audio) - 8:
        raise invalid_audio()
    try:
        with wave.open(io.BytesIO(audio), "rb") as recording:
            channels, width, rate, frames, mode, _ = recording.getparams()
            if (channels, width, rate, mode) != (1, 2, SAMPLE_RATE, "NONE"):
                raise invalid_audio()
            if not SAMPLE_RATE // 4 <= frames <= SAMPLE_RATE * MAX_SECONDS:
                raise invalid_audio()
            if len(recording.readframes(frames)) != frames * width:
                raise invalid_audio()
    except (EOFError, OSError, struct.error, wave.Error):
        raise invalid_audio() from None


async def transcribe_audio(
    audio: bytes, *, api_key: str, model: str, language: VoiceLanguage | None
) -> str:
    fields = {
        "model": model,
        "response_format": "json",
        "prompt": (
            "Preserve the language(s) spoken. Healthcare planning vocabulary: "
            "Darbhanga (达尔班加), Bihar, NFHS-5 survey, CT, MRI, verification queue, "
            "senarai semakan data hospital, tinjauan, pembedahan kecemasan, "
            "资料核查清单, 卫生调查, 急诊手术。"
        ),
    }
    if language:
        if model == "gpt-transcribe":
            fields["languages[]"] = "cmn" if language == "zh" else language
        else:
            fields["language"] = language
    try:
        async with asyncio.timeout(22), httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                TRANSCRIPTION_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                files={"file": ("voice-note.wav", audio, "audio/wav")},
                data=fields,
            )
            response.raise_for_status()
            payload = response.json()
            text = payload.get("text") if isinstance(payload, dict) else None
    except (TimeoutError, httpx.HTTPError, ValueError):
        raise ApplicationError(
            ErrorCode.OPTIONAL_SERVICE_UNAVAILABLE,
            "The transcription service could not complete this request.",
            "Try again or type your question.", status_code=503,
        ) from None
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 1200:
        raise ApplicationError(
            ErrorCode.VALIDATION_ERROR, "No usable transcript was received.",
            "Record a shorter, clearer note or type your question.", status_code=422,
        )
    return text.strip()
