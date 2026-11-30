"""Shared redaction for personal, financial and credential data in activity records."""
import re


_SENSITIVE_AUDIT_KEY_MARKERS = (
    "email", "phone", "mobile", "address", "iban", "bankaccount",
    "accountnumber", "taxid", "taxidentifier", "nationalid", "passport",
    "password", "token", "apikey", "secret", "contactname", "contactperson",
    "firstname", "lastname", "fullname", "personname",
)
_EMAIL_PATTERN = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
_PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+?\d[\d .()/-]{7,}\d)(?!\w)")
_IBAN_PATTERN = re.compile(r"(?i)\b[A-Z]{2}\d{2}(?:[\s-]?[A-Z0-9]){11,30}\b")


def redact_audit_value(value, key: str | None = None):
    """Mask common personal, financial, and credential fields in audit views/exports."""
    normalized_key = re.sub(r"[^a-z0-9]", "", str(key or "").lower())
    if any(marker in normalized_key for marker in _SENSITIVE_AUDIT_KEY_MARKERS):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {item_key: redact_audit_value(item, str(item_key))
                for item_key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_audit_value(item) for item in value]
    if isinstance(value, str):
        value = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", value)
        value = _PHONE_PATTERN.sub("[REDACTED_PHONE]", value)
        return _IBAN_PATTERN.sub("[REDACTED_IBAN]", value)
    return value

