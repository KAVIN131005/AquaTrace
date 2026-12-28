"""Optional SMTP Email Alert Dispatcher (PDF Enhancement #7).

Reads SMTP configuration from AquaTrace/.env:
  SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASSWORD,
  SMTP_FROM, ALERT_EMAIL_TO (comma-separated recipients)

Never fakes delivery: if SMTP env vars are missing, transparently returns
`{"configured": False, "sent": False, "reason": "..."}`.
"""
from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Any


def smtp_status() -> dict[str, Any]:
    host = os.environ.get("SMTP_HOST", "").strip()
    user = os.environ.get("SMTP_USER", "").strip()
    pwd = os.environ.get("SMTP_PASSWORD", "").strip()
    to_addr = os.environ.get("ALERT_EMAIL_TO", "").strip()
    missing = [
        k for k, v in (
            ("SMTP_HOST", host),
            ("SMTP_USER", user),
            ("SMTP_PASSWORD", pwd),
            ("ALERT_EMAIL_TO", to_addr),
        ) if not v
    ]
    return {
        "configured": len(missing) == 0,
        "requires_key": True,
        "missing": missing,
    }


def send_alert_email(subject: str, body: str) -> dict[str, Any]:
    """Send an incident alert email via configured SMTP server."""
    status = smtp_status()
    if not status["configured"]:
        return {
            "configured": False,
            "sent": False,
            "reason": f"SMTP not configured (missing: {', '.join(status['missing'])})",
        }

    host = os.environ.get("SMTP_HOST", "").strip()
    port = int(os.environ.get("SMTP_PORT", "587").strip() or 587)
    user = os.environ.get("SMTP_USER", "").strip()
    pwd = os.environ.get("SMTP_PASSWORD", "").strip()
    sender = os.environ.get("SMTP_FROM", user).strip() or user
    recipients = [x.strip() for x in os.environ.get("ALERT_EMAIL_TO", "").split(",") if x.strip()]

    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = f"[Ocean Trace Alert] {subject}"
    msg.set_content(body)

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            if port in (587, 25):
                server.starttls()
                server.ehlo()
            server.login(user, pwd)
            server.send_message(msg)
        return {"configured": True, "sent": True, "recipients": len(recipients)}
    except Exception as exc:
        return {"configured": True, "sent": False, "reason": f"{type(exc).__name__}: {exc}"}
