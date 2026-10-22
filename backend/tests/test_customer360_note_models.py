"""Private-note reminder validation."""

import pytest
from pydantic import ValidationError

from customer360_models import Note


def test_note_reminder_is_normalized_to_utc():
    note = Note.model_validate({"text": "Call about renewal", "reminder_at": "2026-10-22T09:30:00+03:00"})
    assert note.reminder_at == "2026-10-22T06:30:00+00:00"


def test_note_reminder_requires_an_explicit_timezone():
    with pytest.raises(ValidationError):
        Note.model_validate({"text": "Call about renewal", "reminder_at": "2026-10-22T09:30:00"})
