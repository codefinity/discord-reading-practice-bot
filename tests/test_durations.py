"""Feature 3: reading the times the moderator types."""

from datetime import timedelta

import pytest

from bot.core.domain.errors import InvalidSessionTime, InvalidTurnTime, TurnLongerThanSession
from bot.core.domain.reading_session import clean_session_time, clean_turn_time, parse_duration


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("5", timedelta(minutes=5)),
        (" 5 ", timedelta(minutes=5)),
        ("05", timedelta(minutes=5)),
        ("1:30", timedelta(minutes=1, seconds=30)),
        ("0:45", timedelta(seconds=45)),
        ("10:05", timedelta(minutes=10, seconds=5)),
        ("240", timedelta(hours=4)),
    ],
)
def test_parses_minutes_or_minutes_and_seconds(raw, expected):
    assert parse_duration(raw) == expected


@pytest.mark.parametrize(
    "raw",
    ["", "  ", "abc", "1.5", "-5", "+5", ":30", "1:", "1:3", "1:300", "1:60", "1:30:00", "5m", "12345", "５"],
)
def test_refuses_anything_else(raw):
    assert parse_duration(raw) is None


@pytest.mark.parametrize("raw", ["2", "30", "240", "4:00"])
def test_session_time_accepts_2_to_240_minutes(raw):
    assert clean_session_time(raw) == parse_duration(raw)


@pytest.mark.parametrize("raw", ["0", "1", "1:59", "241", "240:01", "soon"])
def test_session_time_refuses_anything_outside_2_to_240_minutes(raw):
    with pytest.raises(InvalidSessionTime):
        clean_session_time(raw)


@pytest.mark.parametrize("raw", ["0:30", "1", "1:30", "3", "60"])
def test_turn_time_accepts_30_seconds_to_an_hour(raw):
    assert clean_turn_time(raw, timedelta(hours=4)) == parse_duration(raw)


@pytest.mark.parametrize("raw", ["0", "0:29", "60:01", "61", "a while"])
def test_turn_time_refuses_anything_outside_30_seconds_to_an_hour(raw):
    with pytest.raises(InvalidTurnTime):
        clean_turn_time(raw, timedelta(hours=4))


def test_turn_time_may_be_as_long_as_the_session():
    assert clean_turn_time("5", timedelta(minutes=5)) == timedelta(minutes=5)


def test_turn_time_refuses_more_than_the_session():
    with pytest.raises(TurnLongerThanSession):
        clean_turn_time("5:01", timedelta(minutes=5))
