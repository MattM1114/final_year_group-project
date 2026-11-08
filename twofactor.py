"""
twofactor.py
------------
One-time email codes for EyeWatt. They are used for two things:

  * Two-factor login: after the password is correct, a 6-digit code is emailed
    and the user must type it in before they are logged in.
  * Email verification: when someone registers, the same kind of code proves
    the email address really exists and belongs to them.

How it stays safe:
  * The code is stored only as an HMAC hash, never as plain text.
  * A code lasts 10 minutes, works once, and is burned after 5 wrong guesses.
  * Asking for a new code is limited (30 s between codes, 6 per hour).

Sending email needs an SMTP account. Set these environment variables:
    SMTP_HOST       e.g. smtp.gmail.com        (if missing -> DEV MODE below)
    SMTP_PORT       587 (default)
    SMTP_USER       the mailbox login
    SMTP_PASSWORD   its password / app password
    MAIL_FROM       optional, defaults to SMTP_USER
    SMTP_SECURITY   starttls (default), ssl or none

DEV MODE: when SMTP_HOST is not set, no email is sent. The code is printed in
the Flask terminal instead, so you can still log in while developing.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from flask import current_app

from database import AuthCode, db

CODE_LENGTH = 6
CODE_LIFETIME_MINUTES = 10
MAX_WRONG_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 30
MAX_CODES_PER_HOUR = 6
PURPOSES = ("login", "register")


class EmailDeliveryError(Exception):
    """Raised when the SMTP server refuses or can't be reached."""


def _now() -> datetime:
    """Current UTC time as a naive datetime (matches the database columns)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash_code(user_id: int, purpose: str, code: str) -> str:
    """HMAC the code with the app's SECRET_KEY so a stolen DB can't reveal it."""
    key = str(current_app.config["SECRET_KEY"]).encode("utf-8")
    message = f"{user_id}:{purpose}:{code}".encode("utf-8")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def mask_email(email: str) -> str:
    """thabo@gmail.com -> t***o@gmail.com (shown on screen instead of the full address)."""
    local, _, domain = (email or "").partition("@")
    if len(local) <= 2:
        return f"{local[:1]}***@{domain}"
    return f"{local[0]}***{local[-1]}@{domain}"


def delivery_mode() -> str:
    """"email" when an SMTP server is configured, otherwise "console" (DEV MODE)."""
    return "email" if os.environ.get("SMTP_HOST", "").strip() else "console"


@dataclass
class IssueResult:
    code: str | None = None
    row: AuthCode | None = None
    error: str | None = None
    retry_after: int = 0
    # True when we refused only because a still-valid code was sent moments ago.
    already_sent: bool = False


def issue_code(user, purpose: str) -> IssueResult:
    """Create a fresh code for this user. Older unused codes stop working."""
    if purpose not in PURPOSES:
        raise ValueError("Unknown code purpose.")
    now = _now()

    latest = (
        AuthCode.query.filter_by(user_id=user.id, purpose=purpose)
        .order_by(AuthCode.created_at.desc(), AuthCode.id.desc())
        .first()
    )
    # Only slow people down while their last code is still waiting to be used.
    # Once it has been used, a new login may ask for a fresh code straight away.
    if latest is not None and latest.consumed_at is None:
        wait = RESEND_COOLDOWN_SECONDS - (now - latest.created_at).total_seconds()
        if wait > 0:
            seconds = int(wait) + 1
            return IssueResult(
                error=f"Please wait {seconds} seconds before asking for a new code.",
                retry_after=seconds,
                already_sent=True,
            )

    recent = AuthCode.query.filter(
        AuthCode.user_id == user.id,
        AuthCode.purpose == purpose,
        AuthCode.created_at >= now - timedelta(hours=1),
    ).count()
    if recent >= MAX_CODES_PER_HOUR:
        return IssueResult(
            error="Too many codes requested. Please try again in an hour.",
            retry_after=3600,
        )

    # Retire any earlier code that was never used.
    AuthCode.query.filter(
        AuthCode.user_id == user.id,
        AuthCode.purpose == purpose,
        AuthCode.consumed_at.is_(None),
    ).update({"consumed_at": now}, synchronize_session=False)

    code = "".join(secrets.choice("0123456789") for _ in range(CODE_LENGTH))
    row = AuthCode(
        user_id=user.id,
        purpose=purpose,
        code_hash=_hash_code(user.id, purpose, code),
        expires_at=now + timedelta(minutes=CODE_LIFETIME_MINUTES),
        created_at=now,
    )
    db.session.add(row)
    db.session.commit()
    return IssueResult(code=code, row=row)


def check_code(user, purpose: str, submitted) -> tuple[str, int]:
    """Check a typed code. Returns (status, attempts_left).

    status is one of: "ok", "invalid", "malformed", "expired", "locked", "none".
    A correct code is used up immediately, so it can't be replayed.
    """
    typed = "".join(str(submitted or "").split())
    row = (
        AuthCode.query.filter_by(user_id=user.id, purpose=purpose, consumed_at=None)
        .order_by(AuthCode.created_at.desc(), AuthCode.id.desc())
        .first()
    )
    if row is None:
        return "none", 0

    now = _now()
    if row.expires_at <= now:
        row.consumed_at = now
        db.session.commit()
        return "expired", 0
    if row.attempts >= MAX_WRONG_ATTEMPTS:
        row.consumed_at = now
        db.session.commit()
        return "locked", 0

    if not (typed.isdigit() and len(typed) == CODE_LENGTH):
        return "malformed", MAX_WRONG_ATTEMPTS - row.attempts

    if hmac.compare_digest(row.code_hash, _hash_code(user.id, purpose, typed)):
        row.consumed_at = now
        db.session.commit()
        return "ok", MAX_WRONG_ATTEMPTS - row.attempts

    row.attempts += 1
    left = MAX_WRONG_ATTEMPTS - row.attempts
    if left <= 0:
        row.consumed_at = now
        db.session.commit()
        return "locked", 0
    db.session.commit()
    return "invalid", left


def send_code_email(to_email: str, code: str, purpose: str) -> str:
    """Email the code. Returns "email" when sent, or "console" in DEV MODE."""
    reason = (
        "to finish creating your EyeWatt account"
        if purpose == "register"
        else "to finish logging in to EyeWatt"
    )
    host = os.environ.get("SMTP_HOST", "").strip()

    if not host:
        current_app.logger.warning(
            "\n" + "=" * 62 +
            "\nEYEWATT DEV MODE - SMTP_HOST is not set, so no email was sent."
            "\nTwo-factor code for %s (%s): %s\n" + "=" * 62,
            to_email, purpose, code,
        )
        return "console"

    port = int(os.environ.get("SMTP_PORT", "587"))
    user = os.environ.get("SMTP_USER", "")
    password = os.environ.get("SMTP_PASSWORD", "")
    sender = os.environ.get("MAIL_FROM") or user or "no-reply@eyewatt.local"
    security = os.environ.get("SMTP_SECURITY", "starttls").lower()

    message = EmailMessage()
    message["Subject"] = "Your EyeWatt verification code"
    message["From"] = sender
    message["To"] = to_email
    message.set_content(
        f"Hi,\n\nYour EyeWatt code {reason} is:\n\n    {code}\n\n"
        f"It expires in {CODE_LIFETIME_MINUTES} minutes and can only be used once.\n"
        "If you didn't try to log in or sign up, ignore this email. Nobody can "
        "get into your account without this code.\n\n- EyeWatt\n"
    )

    try:
        context = ssl.create_default_context()
        if security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=15)
        with server:
            if security == "starttls":
                server.starttls(context=context)
            if user:
                server.login(user, password)
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as error:
        current_app.logger.error("Could not send two-factor email to %s: %s", to_email, error)
        raise EmailDeliveryError(str(error)) from error
    return "email"
