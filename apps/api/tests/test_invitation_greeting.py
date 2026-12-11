"""CP-04 (v2.30.0) - the invitation salutation is "Dear <First name>," or
"Hello,", resolved by the one shared resolver for every invitation path."""

from __future__ import annotations

import pytest

from app.services.mail import render_invitation_email
from app.services.mail.greeting import (
    first_name_from_email,
    resolve_first_name,
    resolve_invitation_greeting,
)


@pytest.mark.parametrize(
    ("email", "expected"),
    [
        ("yasiru.desilva@example.com", "Dear Yasiru,"),
        ("madushanka.weeriyasinghe@example.com", "Dear Madushanka,"),
        ("PETER.WARD@example.com", "Dear Peter,"),
        ("julie-anne.ward@example.com", "Dear Julie-Anne,"),
        ("o'brien.kate@example.com", "Dear O'Brien,"),
        ("david@example.com", "Dear David,"),
        ("yasiru.desilva+portal@example.com", "Dear Yasiru,"),
        ("  Yasiru.DeSilva@example.com  ", "Dear Yasiru,"),
        ("émilie.dupont@example.fr", "Dear Émilie,"),
        ("ÉMILIE.DUPONT@example.fr", "Dear Émilie,"),
        ("zoë@example.com", "Dear Zoë,"),
    ],
)
def test_greeting_derived_from_email(email, expected):
    assert resolve_invitation_greeting(email=email) == expected


@pytest.mark.parametrize(
    "email",
    [
        "info@example.com",
        "accounts@example.com",
        "support@example.com",
        "admin@example.com",
        "sales@example.com",
        "hello@example.com",
        "noreply@example.com",
        "no-reply@example.com",
        "team@example.com",
        "office@example.com",
        "contact@example.com",
        "billing@example.com",
        "hr@example.com",
        "INFO@example.com",
        "support+portal@example.com",
        "info.desk@example.com",
    ],
)
def test_generic_mailboxes_get_hello(email):
    assert resolve_invitation_greeting(email=email) == "Hello,"


@pytest.mark.parametrize(
    "email",
    [
        None,
        "",
        "   ",
        "no-at-sign",
        "@example.com",
        "a@b@c.com",
        "user@",
        "j.smith@example.com",
        "123.456@example.com",
        "x_y@example.com",
        "+tag@example.com",
        ".lead@example.com",
        "<script>@example.com",
    ],
)
def test_missing_or_malformed_gets_hello(email):
    assert resolve_invitation_greeting(email=email) == "Hello,"


def test_existing_first_name_wins_over_email():
    assert resolve_invitation_greeting(email="ywd@example.com", first_name="Yasiru") == "Dear Yasiru,"
    assert resolve_invitation_greeting(email="info@example.com", first_name="Julie-Anne") == ("Dear Julie-Anne,")
    # normalised case for an all-lower/all-upper stored value; mixed case kept as recorded
    assert resolve_first_name(email="", first_name="peter") == "Peter"
    assert resolve_first_name(email="", first_name="McKenzie") == "McKenzie"


def test_unusable_stored_first_name_falls_back_to_email():
    assert resolve_invitation_greeting(email="david@example.com", first_name="  ") == "Dear David,"
    assert resolve_invitation_greeting(email="david@example.com", first_name="Mary Jane") == "Dear David,"
    assert resolve_invitation_greeting(email="david@example.com", first_name="<script>") == "Dear David,"


def test_first_name_from_email_single_name():
    assert first_name_from_email("david@example.com") == "David"


def test_rendered_html_and_text_use_greeting_and_never_the_raw_local_part():
    _s, html_body, text_body = render_invitation_email(
        recipient_email="yasiru.desilva@example.com", portal_url="https://portal.example.com"
    )
    assert ">Dear Yasiru,</p>" in html_body
    assert "Dear Yasiru,\n\n" in text_body
    for body in (html_body, text_body):
        assert "Hi " not in body
        assert "yasiru.desilva" not in body


def test_rendered_generic_mailbox_says_hello():
    _s, html_body, text_body = render_invitation_email(
        recipient_email="info@example.com", portal_url="https://portal.example.com"
    )
    assert ">Hello,</p>" in html_body and "Hello,\n\n" in text_body


def test_greeting_is_html_escaped():
    # The resolver rejects markup in a first name, so it can never be rendered...
    _s, html_body, _t = render_invitation_email(
        recipient_email="x@example.com",
        first_name="<script>alert(1)</script>",
        portal_url="https://portal.example.com",
    )
    assert "<script>" not in html_body
    # ...and the template escapes whatever greeting it is given (apostrophe here).
    _s, html_body, text_body = render_invitation_email(
        recipient_email="o'brien@example.com", portal_url="https://portal.example.com"
    )
    assert "Dear O&#x27;Brien," in html_body
    assert "Dear O'Brien," in text_body
