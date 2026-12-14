"""Next reader: the reader finishes their turn early, or the moderator skips a reader who isn't there."""

import asyncio

import pytest

from bot.core.domain.errors import NoSessionHere, NoTurnToEnd, NotTheReader
from bot.core.ports.driving.commands.reading_session import ReaderRequest
from tests.fakes import (
    CHANNEL_ID,
    MODERATOR_ID,
    OTHER_CHANNEL_ID,
    READER_A,
    READER_B,
    advance,
    at,
    start,
)


def end_turn(use_cases, actor_id, channel_id=CHANNEL_ID):
    return asyncio.run(use_cases.end_turn.execute(ReaderRequest(channel_id, actor_id)))


@pytest.fixture(autouse=True)
def reading(use_cases, clock):
    """READER_A reads from 60, and READER_B waits."""
    start(use_cases, clock, readers=(READER_A, READER_B))
    advance(use_cases, clock, 40)
    advance(use_cases, clock, 60)
    clock.set(100)


@pytest.mark.parametrize("actor_id", [READER_A, MODERATOR_ID])
def test_the_reader_or_the_moderator_ends_the_turn_and_the_next_starts_10_seconds_later(
    use_cases, clock, sessions, actor_id
):
    assert end_turn(use_cases, actor_id) == READER_A
    session = sessions.sessions[CHANNEL_ID]
    assert (session.current, session.next_turn_at) == (None, at(110))
    assert advance(use_cases, clock, 110).events[0].turn.reader_id == READER_B


def test_anyone_else_is_refused(use_cases, sessions):
    with pytest.raises(NotTheReader):
        end_turn(use_cases, READER_B)
    assert sessions.sessions[CHANNEL_ID].current is not None


def test_there_is_no_turn_to_end_between_turns(use_cases, clock):
    advance(use_cases, clock, 240)
    with pytest.raises(NoTurnToEnd):
        end_turn(use_cases, MODERATOR_ID)


def test_there_is_no_turn_to_end_without_a_session(use_cases):
    with pytest.raises(NoSessionHere):
        end_turn(use_cases, MODERATOR_ID, channel_id=OTHER_CHANNEL_ID)
