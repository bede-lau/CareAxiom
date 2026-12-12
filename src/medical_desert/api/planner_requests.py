from __future__ import annotations

import asyncio
from collections import deque
from threading import Lock
from time import monotonic

from fastapi import Request
from starlette.requests import ClientDisconnect

from medical_desert.application.errors import ApplicationError
from medical_desert.domain.models import ErrorCode

MAX_QUESTION_BYTES = 12_000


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


async def read_bounded_body(request: Request, maximum: int) -> bytes:
    length = request.headers.get("content-length")

    def too_large() -> ApplicationError:
        return ApplicationError(
            ErrorCode.VALIDATION_ERROR, "The request exceeds the size limit.",
            "Send a shorter question.", status_code=413,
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
            ErrorCode.VALIDATION_ERROR, "The request was interrupted.",
            "Reconnect and retry.", status_code=408,
        ) from None
    return bytes(body)
