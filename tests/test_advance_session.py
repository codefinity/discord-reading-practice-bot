"""Features 8, 9, 11 and 12 through the AdvanceSession use case, as the Discord client runs it.

Times are in seconds after T0, when the session is opened. The moderator
starts it at 40 (see test_timeline.py).
"""

import asyncio

from bot.core.domain.reading_session import (
    EndReason,
    ReaderSkipped,
    ReaderWarned,
    Turn,
    TurnStarted,
    WaitingForReaders,
)
from bot.core.ports.driving.commands.housekeeping import SessionProgress
from tests.fakes import (
    CHANNEL_ID,
    OTHER_CHANNEL_ID,
    READER_A,
    READER_B,
    SESSION_ID,
    VOICE_ID,
    advance,
    at,
    begin,
    join,
    open_session,
    start,
)


def test_a_whole_session_from_opening_to_an_empty_queue(use_cases, clock, sessions, history):
    open_session(use_cases)
    progress = advance(use_cases, clock, 0)
    assert progress == SessionProgress(events=(), ended=None, next_due=at(15 * 60))

    clock.set(5)
    join(use_cases, READER_A)
    progress = advance(use_cases, clock, 5)
    assert (progress.events, progress.next_due) == ((), at(15 * 60))

    begin(use_cases, clock, 40)
    progress = advance(use_cases, clock, 40)
    assert progress.events == (ReaderWarned(reader_id=READER_A, turn_starts_at=at(60)),)
    assert progress.next_due == at(60)

    progress = advance(use_cases, clock, 60)
    assert progress.events == (TurnStarted(Turn(reader_id=READER_A, started_at=at(60), ends_at=at(240))),)
    assert progress.next_due == at(230)

    clock.set(100)
    join(use_cases, READER_B)
    assert advance(use_cases, clock, 230).events == (ReaderWarned(reader_id=READER_B, turn_starts_at=at(250)),)
    assert advance(use_cases, clock, 240).events == ()
    assert advance(use_cases, clock, 250).events == (
        TurnStarted(Turn(reader_id=READER_B, started_at=at(250), ends_at=at(430))),
    )

    assert advance(use_cases, clock, 430).ended is None
    progress = advance(use_cases, clock, 440)  # nobody is in the queue: the session waits 5 minutes
    assert (progress.events, progress.ended, progress.next_due) == (
        (WaitingForReaders(ends_at=at(740)),),
        None,
        at(740),
    )
    progress = advance(use_cases, clock, 740)
    assert progress.events == ()
    assert progress.ended is not None
    assert (progress.ended.reason, progress.ended.turns_taken) == (EndReason.QUEUE_EMPTY, 2)
    assert progress.next_due is None
    assert sessions.sessions == {}
    assert history.ended == {SESSION_ID: EndReason.QUEUE_EMPTY}


def test_the_session_ends_when_its_time_is_up(use_cases, clock, history):
    start(use_cases, clock, session_time="5", readers=(READER_A, READER_B))
    for seconds in (40, 60, 230, 240, 250):
        advance(use_cases, clock, seconds)
    progress = advance(use_cases, clock, 340)  # 5 minutes after the start, B's turn was cut to 90 seconds
    assert progress.ended is not None and progress.ended.reason == EndReason.TIME_UP
    assert history.ended == {SESSION_ID: EndReason.TIME_UP}


def test_advancing_a_channel_without_a_session_reports_nothing(use_cases, clock):
    start(use_cases, clock)
    assert advance(use_cases, clock, 60, channel_id=OTHER_CHANNEL_ID) == SessionProgress(
        events=(), ended=None, next_due=None
    )


def test_what_advance_changes_is_saved(use_cases, clock):
    start(use_cases, clock)
    advance(use_cases, clock, 60)
    view = asyncio.run(use_cases.get_session.execute(CHANNEL_ID))
    assert view is not None and view.reading is not None
    assert view.reading.reader_id == READER_A
    assert view.queue == ()


def test_a_session_not_started_in_time_is_cancelled_and_not_recorded(use_cases, clock, sessions, history):
    open_session(use_cases)
    join(use_cases, READER_A)
    assert advance(use_cases, clock, 15 * 60 - 1).ended is None
    progress = advance(use_cases, clock, 15 * 60)
    assert progress.ended is not None
    assert (progress.ended.reason, progress.ended.started_at) == (EndReason.NOT_STARTED, None)
    assert progress.next_due is None
    assert sessions.sessions == {}
    assert (history.started, history.ended) == ({}, {})


def test_a_reader_who_left_the_voice_channel_is_skipped_when_their_turn_is_due(use_cases, clock, voice):
    start(use_cases, clock, readers=(READER_A, READER_B))
    advance(use_cases, clock, 40)
    voice.leave(READER_A)
    assert advance(use_cases, clock, 60).events == (
        ReaderSkipped(READER_A),
        TurnStarted(Turn(reader_id=READER_B, started_at=at(60), ends_at=at(240))),
    )


def test_a_reader_back_in_the_voice_channel_in_time_reads(use_cases, clock, voice):
    start(use_cases, clock)
    voice.leave(READER_A)
    advance(use_cases, clock, 40)
    voice.channels[READER_A] = VOICE_ID
    assert advance(use_cases, clock, 60).events == (
        TurnStarted(Turn(reader_id=READER_A, started_at=at(60), ends_at=at(240))),
    )
