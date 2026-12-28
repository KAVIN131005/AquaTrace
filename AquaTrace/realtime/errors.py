"""Structured error handling for real-time external API integrations.

Every failure reports the exact external service, stage, HTTP status code,
and actionable diagnostic message. No silent fallbacks to dummy/fake data.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class RealtimeAPIError(Exception):
    """Typed error raised when an external API call or processing stage fails."""

    def __init__(
        self,
        service: str,
        stage: str,
        message: str,
        status_code: int = 502,
        upstream_status: Optional[int] = None,
        details: Optional[Any] = None,
    ) -> None:
        super().__init__(message)
        self.service = service
        self.stage = stage
        self.message = message
        self.status_code = status_code
        self.upstream_status = upstream_status
        self.details = details

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "ok": False,
            "service": self.service,
            "stage": self.stage,
            "status_code": self.status_code,
            "upstream_status": self.upstream_status,
            "error": self.message,
            "timestamp": utc_now_iso(),
        }
        if self.details is not None:
            payload["details"] = self.details
        return payload


def ok_payload(service: str, stage: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "ok": True,
        "service": service,
        "stage": stage,
        "timestamp": utc_now_iso(),
        **data,
    }


def extract_http_detail(response) -> str:
    """Safely extract a readable error message from an httpx.Response."""
    try:
        body = response.json()
        if isinstance(body, dict):
            for key in ("error_description", "message", "detail", "error", "title"):
                val = body.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()[:600]
                if isinstance(val, dict):
                    inner = val.get("message") or val.get("description")
                    if isinstance(inner, str) and inner.strip():
                        return inner.strip()[:600]
            return str(body)[:600]
        return str(body)[:600]
    except Exception:
        text = getattr(response, "text", "") or ""
        return text.strip()[:600] or f"HTTP {response.status_code}"
