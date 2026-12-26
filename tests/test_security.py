import pytest

from app.security import ValidationError, clean_text, in_scope, normalize_identifier


def test_email_normalised():
    assert normalize_identifier("email", "  Me@Example.COM ") == "me@example.com"


@pytest.mark.parametrize("kind,value", [("email", "not-an-email"), ("domain", "bad domain"),
                                        ("username", "a b"), ("phone", "12"), ("other", "x")])
def test_invalid_rejected(kind, value):
    with pytest.raises(ValidationError):
        normalize_identifier(kind, value)


def test_domain_strips_scheme_and_www():
    assert normalize_identifier("domain", "https://www.Example.com/path") == "example.com"


def test_phone_e164():
    assert normalize_identifier("phone", "+968 9123 4567") == "+96891234567"


def test_control_and_bidi_chars_removed():
    assert clean_text("abc‮def\u0000") == "abcdef"


def test_scope_includes_email_domain_only():
    ids = [("email", "me@example.com")]
    assert in_scope("email", "ME@example.com", ids)
    assert in_scope("domain", "example.com", ids)
    assert not in_scope("email", "someone.else@example.com", ids)
    assert not in_scope("username", "me", ids)
