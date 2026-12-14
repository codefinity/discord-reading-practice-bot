"""Features 6 and 7: joining and leaving the queue through the use cases."""

import asyncio

import pytest

from bot.core.domain.errors import AlreadyInQueue, NoSessionHere, NotInQueue, NotInVoiceChannel
from bot.core.ports.driving.commands.moderator_controls import ModeratorRequest
from bot.core.ports.driving.commands.reading_session import ReaderRequest
from tests.fakes import (
    CHANNEL_ID,
    MODERATOR_ID,
    OTHER_CHANNEL_ID,
    OTHER_VOICE_ID,
    READER_A,
    READER_B,
    READER_C,
    VOICE_ID,
    join,
    open_session,
)


def leave(use_cases, member_id, channel_id=CHANNEL_ID):
    asyncio.run(use_cases.leave_queue.execute(ReaderRequest(channel_id, member_id)))


@pytest.fixture(autouse=True)
def session(use_cases):
    """A session waiting to start, with nobody in its queue. Members join a started one the same way."""
    open_session(use_cases)


def test_joining_returns_the_place_in_the_queue_and_saves_it(use_cases, sessions):
    assert [join(use_cases, READER_A), join(use_cases, READER_B)] == [1, 2]
    assert sessions.sessions[CHANNEL_ID].queue == [READER_A, READER_B]


def test_only_members_in_the_sessions_voice_channel_can_join(use_cases, sessions, voice):
    voice.leave(READER_A)
    voice.channels[READER_B] = OTHER_VOICE_ID
    for reader_id in (READER_A, READER_B):
        with pytest.raises(NotInVoiceChannel) as refusal:
            join(use_cases, reader_id)
        assert refusal.value.voice_channel_id == VOICE_ID
    assert sessions.sessions[CHANNEL_ID].queue == []


def test_the_moderator_can_read_too(use_cases):
    assert join(use_cases, MODERATOR_ID) == 1


def test_joining_twice_is_refused_with_the_place(use_cases):
    join(use_cases, READER_A)
    join(use_cases, READER_B)
    with pytest.raises(AlreadyInQueue) as refusal:
        join(use_cases, READER_B)
    assert refusal.value.position == 2


def test_leaving_takes_the_member_out_and_saves_it(use_cases, sessions):
    for reader_id in (READER_A, READER_B, READER_C):
        join(use_cases, reader_id)
    leave(use_cases, READER_B)
    assert sessions.sessions[CHANNEL_ID].queue == [READER_A, READER_C]
    assert join(use_cases, READER_B) == 3


def test_leaving_when_not_in_the_queue_is_refused(use_cases):
    with pytest.raises(NotInQueue):
        leave(use_cases, READER_A)


def test_there_is_no_queue_to_join_in_a_channel_without_a_session(use_cases):
    with pytest.raises(NoSessionHere):
        join(use_cases, READER_A, channel_id=OTHER_CHANNEL_ID)
    with pytest.raises(NoSessionHere):
        leave(use_cases, READER_A, channel_id=OTHER_CHANNEL_ID)


def test_there_is_no_queue_to_join_once_the_moderator_has_ended_the_session(use_cases):
    asyncio.run(use_cases.end_session.execute(ModeratorRequest(CHANNEL_ID, MODERATOR_ID)))
    with pytest.raises(NoSessionHere):
        join(use_cases, READER_A)
