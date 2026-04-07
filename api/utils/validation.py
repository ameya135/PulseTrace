from __future__ import annotations

import re
from typing import Any

from pydantic import field_validator


def validate_password_strength(password: str) -> tuple[bool, list[str]]:
    """
    Validate password strength according to NIST guidelines.

    Returns (is_valid, list_of_errors).
    """
    errors: list[str] = []

    if len(password) < 8:
        errors.append("Password must be at least 8 characters long")

    if len(password) > 128:
        errors.append("Password must be no more than 128 characters long")

    if not re.search(r"[A-Z]", password):
        errors.append("Password must contain at least one uppercase letter")

    if not re.search(r"[a-z]", password):
        errors.append("Password must contain at least one lowercase letter")

    if not re.search(r"\d", password):
        errors.append("Password must contain at least one digit")

    if not re.search(r"[!@#$%^&*()_+\-=\[\]{};':\"\\|,.<>\/?]", password):
        errors.append("Password must contain at least one special character")

    # Check for common weak passwords
    weak_patterns = [
        r"password",
        r"123456",
        r"qwerty",
        r"letmein",
        r"admin",
    ]
    for pattern in weak_patterns:
        if re.search(pattern, password, re.IGNORECASE):
            errors.append("Password contains a common weak pattern")
            break

    return (len(errors) == 0, errors)


def validate_email_rfc(email: str) -> tuple[bool, str | None]:
    """
    Validate email according to RFC 5322.

    Returns (is_valid, error_message).
    """
    # RFC 5322 compliant regex (simplified for practical use)
    email_regex = re.compile(
        r"^(?:[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
        r"|\"(?:[\x01-\x08\x0b\x0c\x0e-\x1f\x21\x23-\x5b\x5d-"
        r"\x7f]|\\[\x01-\x09\x0b\x0c\x0e-\x7f])*\")@(?:(?:[a-z0-9](?:[a-"
        r"z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?|\[(?:(?:25[0-"
        r"5]|2[0-4][0-9]|[01]?[0-9][0-9]?)\.){3}(?:25[0-5]|2[0-4][0-9]|[01]?"
        r"[0-9][0-9]?|[a-z0-9-]*[a-z0-9]:(?:[\x01-\x08\x0b\x0c\x0e-\x1f\x21"
        r"-\x5a\x53-\x7f]|\\[\x01-\x09\x0b\x0c\x0e-\x7f])+)\])$",
        re.IGNORECASE,
    )

    if not email_regex.match(email):
        return (False, "Invalid email format")

    return (True, None)


def validate_json_schema(data: Any, required_fields: list[str]) -> tuple[bool, list[str]]:
    """
    Validate that JSON data contains required fields and has correct structure.

    Returns (is_valid, list_of_errors).
    """
    errors: list[str] = []

    if not isinstance(data, dict):
        errors.append("Data must be a JSON object")
        return (False, errors)

    for field in required_fields:
        if field not in data:
            errors.append(f"Missing required field: {field}")

    return (len(errors) == 0, errors)


def validate_alert_channel(channel: str) -> bool:
    """Validate alert channel format."""
    if not channel or not isinstance(channel, str):
        return False

    # Email format
    if "@" in channel:
        is_valid, _ = validate_email_rfc(channel)
        return is_valid

    # Webhook URL format
    if channel.startswith(("http://", "https://")):
        return bool(re.match(r"^https?://[\w\-]+(\.[\w\-]+)+[/#?]?.*$", channel))

    # Slack format
    if channel.startswith("slack:"):
        return len(channel) > 7

    # Discord format
    if channel.startswith("discord:"):
        return len(channel) > 9

    return False


def sanitize_string_for_prompt(text: str | None, max_length: int = 10_000) -> str:
    """
    Sanitize string for use in LLM prompts to prevent injection.

    Returns sanitized string or empty string if None/invalid.
    """
    if text is None:
        return ""

    # Remove null bytes and control characters
    sanitized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", text)

    # Limit length
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length]

    return sanitized.strip()


def sanitize_json_keys(data: dict[str, Any]) -> dict[str, Any]:
    """
    Sanitize JSON keys and string values to prevent injection.

    Removes keys with suspicious names and sanitizes string values.
    """
    suspicious_key_patterns = [
        r"__proto__",
        r"constructor",
        r"prototype",
        r"\.\.",
        r"<script",
        r"on\w+",
    ]

    result: dict[str, Any] = {}

    for key, value in data.items():
        # Check key for suspicious patterns
        if any(re.search(pattern, key, re.IGNORECASE) for pattern in suspicious_key_patterns):
            continue

        # Sanitize string values
        if isinstance(value, str):
            value = sanitize_string_for_prompt(value)

        result[key] = value

    return result


# Pydantic validator for passwords
class PasswordValidator:
    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        is_valid, errors = validate_password_strength(v)
        if not is_valid:
            raise ValueError("; ".join(errors))
        return v


# Pydantic validator for emails
class EmailValidator:
    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        is_valid, error = validate_email_rfc(v)
        if not is_valid:
            raise ValueError(error or "Invalid email")
        return v
