"""Input sanitisation, identifier validation and investigation-scope rules."""
from __future__ import annotations

import re
import unicodedata

import phonenumbers

# The only kinds of identifier an investigation may contain.
IDENTIFIER_TYPES = {"email", "username", "domain", "phone"}

# Who the subject is and on what basis the investigation is allowed.
SUBJECT_BASES = {
    "self": "Investigating my own identifiers",
    "owned_asset": "Assets I or my organisation own/control (domain, company mailbox)",
    "authorized_engagement": "Written permission from the subject or client",
}

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+\-]{1,64}@[A-Za-z0-9.\-]{1,253}\.[A-Za-z]{2,63}$")
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?!-)([A-Za-z0-9\-]{1,63}\.)+[A-Za-z]{2,63}$")
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._\-]{1,39}$")
_CONTROL_CHARS = re.compile(r"[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f​-‏‪-‮⁦-⁩]")


class ValidationError(ValueError):
    pass


def clean_text(value: str, max_len: int = 4000) -> str:
    """Normalise unicode, strip control / bidi-override characters, cap length."""
    if not isinstance(value, str):
        raise ValidationError("Expected text")
    value = unicodedata.normalize("NFKC", value)
    value = _CONTROL_CHARS.sub("", value).strip()
    if len(value) > max_len:
        raise ValidationError(f"Text too long (max {max_len} characters)")
    return value


def normalize_identifier(kind: str, value: str) -> str:
    """Validate and return the canonical form of an identifier, or raise."""
    if kind not in IDENTIFIER_TYPES:
        raise ValidationError(f"Unsupported identifier type: {kind}")
    value = clean_text(value, 320)
    if kind == "email":
        value = value.lower()
        if not _EMAIL_RE.match(value):
            raise ValidationError("Invalid email address")
    elif kind == "domain":
        value = value.lower().removeprefix("http://").removeprefix("https://").split("/")[0]
        value = value.removeprefix("www.")
        if not _DOMAIN_RE.match(value):
            raise ValidationError("Invalid domain")
    elif kind == "username":
        value = value.lstrip("@")
        if not _USERNAME_RE.match(value):
            raise ValidationError("Usernames may contain letters, digits, . _ - (max 39)")
    elif kind == "phone":
        try:
            parsed = phonenumbers.parse(value, None)
        except phonenumbers.NumberParseException as exc:
            raise ValidationError("Phone must be in international format, e.g. +968...") from exc
        if not phonenumbers.is_possible_number(parsed):
            raise ValidationError("Phone number is not a possible number")
        value = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    return value


def derived_scope(identifiers: list[tuple[str, str]]) -> set[tuple[str, str]]:
    """Identifiers the agent may query: the declared ones plus the domain of a declared email."""
    scope = set(identifiers)
    for kind, value in identifiers:
        if kind == "email":
            scope.add(("domain", value.split("@", 1)[1]))
    return scope


def in_scope(kind: str, value: str, identifiers: list[tuple[str, str]]) -> bool:
    try:
        value = normalize_identifier(kind, value)
    except ValidationError:
        return False
    return (kind, value) in derived_scope(identifiers)
