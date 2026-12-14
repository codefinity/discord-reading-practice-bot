"""Features 6 to 12, as rules of the ReadingSession entity: starting, the queue, the turns and when the session ends.

Times are in seconds after T0, when the session is opened. The moderator
starts it at 40. With the defaults (30 minutes, 3 minutes for each reader),
the first turn is then due at 60, so its reader is warned at once, and it runs
until 240. The next turn is due at 250. The session's time is up at 1840.
With nobody in the queue when a turn is due, it waits 5 minutes (300 seconds)
for someone to join.
"""

from datetime import timedelta

import pytest

from bot.core.domain.errors import (
    AlreadyInQueue,
    AlreadyModerator,
    AlreadyStarted,
    InvalidExtension,
    NoTurnToEnd,
    NotInQueue,
    NotInVoiceChannel,
    NotStartedYet,
    NotTheReader,
    QueueClosed,
    QueueIsEmpty,
)
from bot.core.domain.reading_session import (
    EndReason,
    PauseTimedOut,
    ReaderSkipped,
    ReaderWarned,
    Turn,
    TurnStarted,
    WaitingForReaders,
)
from tests.fakes import (
    MODERATOR_ID,
    OTHER_VOICE_ID,
    READER_A,
    READER_B,
    READER_C,
    VOICE_ID,
    at,
    new_session,
    started_session,
)


def warned(reader_id, starts_at):
    return [ReaderWarned(reader_id=reader_id, turn_starts_at=at(starts_at))]


def started(reader_id, start, end):
    return [TurnStarted(Turn(reader_id=reader_id, started_at=at(start), ends_at=at(end)))]


def reading_a_from_60(session_minutes=30, others=()):
    """A session where READER_A has read since 60, with others waiting after them."""
    session = started_session(session_minutes=session_minutes)
    session.advance(at(40))
    session.advance(at(60))
    for reader_id in others:
        session.join(reader_id, VOICE_ID)
    return session


# --- Opening and starting -----------------------------------------------------


def test_a_new_session_waits_for_its_moderator_to_start_it():
    session = new_session()
    assert session.moderator_id == MODERATOR_ID
    assert session.queue == []
    assert not session.started
    assert (session.started_at, session.ends_at, session.next_turn_at) == (None, None, None)
    assert session.advance(at(0)) == []
    assert session.next_due(at(0)) == at(15 * 60)  # when it is cancelled


def test_members_can_join_and_leave_before_the_start():
    session = new_session()
    session.join(READER_A, VOICE_ID)
    session.join(READER_B, VOICE_ID)
    session.leave(READER_A)
    assert session.advance(at(100)) == []
    assert session.queue == [READER_B]


def test_starting_starts_the_countdown_and_the_first_turn_20_seconds_later():
    session = started_session()
    assert session.started
    assert session.started_at == at(40)
    assert session.ends_at == at(40 + 30 * 60)
    assert session.next_turn_at == at(60)
    # The first reader is told at once, like every reader, 20 seconds before their turn.
    assert session.advance(at(40)) == warned(READER_A, 60)


def test_a_session_cannot_start_with_nobody_in_the_queue():
    session = new_session()
    with pytest.raises(QueueIsEmpty):
        session.start(at(40))
    assert not session.started


def test_a_session_starts_only_once():
    session = started_session()
    with pytest.raises(AlreadyStarted):
        session.start(at(50))
    assert session.started_at == at(40)


def test_a_session_not_started_within_15_minutes_is_cancelled():
    session = new_session()
    session.join(READER_A, VOICE_ID)
    assert session.advance(at(15 * 60 - 1)) == []
    assert session.ended is None
    assert session.advance(at(15 * 60)) == []
    assert session.ended is not None
    assert (session.ended.reason, session.ended.started_at, session.ended.turns_taken) == (
        EndReason.NOT_STARTED,
        None,
        0,
    )
    assert session.next_due(at(15 * 60)) is None


def test_a_started_session_is_not_cancelled_after_15_minutes():
    session = reading_a_from_60(others=[READER_B, READER_C])
    session.advance(at(15 * 60))
    assert session.ended is None


# --- Feature 6 and 7: the queue -----------------------------------------------


def test_members_join_at_the_back_of_the_queue():
    session = new_session()
    assert [session.join(reader_id, VOICE_ID) for reader_id in (READER_A, READER_B, READER_C)] == [1, 2, 3]
    assert session.queue == [READER_A, READER_B, READER_C]


def test_a_member_cannot_join_twice():
    session = new_session()
    session.join(READER_A, VOICE_ID)
    session.join(READER_B, VOICE_ID)
    with pytest.raises(AlreadyInQueue) as refusal:
        session.join(READER_B, VOICE_ID)
    assert refusal.value.position == 2
    assert session.queue == [READER_A, READER_B]


def test_leaving_moves_everyone_behind_up():
    session = new_session()
    for reader_id in (READER_A, READER_B, READER_C):
        session.join(reader_id, VOICE_ID)
    session.leave(READER_A)
    assert session.queue == [READER_B, READER_C]


@pytest.mark.parametrize("voice_channel_id", [None, OTHER_VOICE_ID])
def test_only_members_in_the_sessions_voice_channel_can_join(voice_channel_id):
    session = new_session()
    with pytest.raises(NotInVoiceChannel) as refusal:
        session.join(READER_A, voice_channel_id)
    assert refusal.value.voice_channel_id == VOICE_ID
    assert session.queue == []


def test_nobody_else_can_join_a_closed_queue_but_its_members_keep_their_places():
    session = new_session()
    session.join(READER_A, VOICE_ID)
    session.join(READER_B, VOICE_ID)
    assert session.set_queue_open(False) is True
    with pytest.raises(QueueClosed):
        session.join(READER_C, VOICE_ID)
    with pytest.raises(AlreadyInQueue):  # more useful than "closed" to a member in it
        session.join(READER_B, VOICE_ID)
    session.leave(READER_A)
    assert session.queue == [READER_B]


def test_a_reopened_queue_can_be_joined_again():
    session = new_session()
    session.set_queue_open(False)
    assert session.set_queue_open(False) is False  # no change
    assert session.set_queue_open(True) is True
    assert session.join(READER_A, VOICE_ID) == 1


def test_the_reader_cannot_join_again_once_the_queue_is_closed():
    session = reading_a_from_60()
    session.set_queue_open(False)
    with pytest.raises(QueueClosed):
        session.join(READER_A, VOICE_ID)


def test_a_session_whose_closed_queue_is_read_ends_after_the_last_turn():
    session = reading_a_from_60(others=[READER_B])
    session.set_queue_open(False)
    session.advance(at(230))
    session.advance(at(250))  # B reads until 430
    session.advance(at(430))
    session.advance(at(440))
    assert session.ended is not None
    assert (session.ended.reason, session.ended.queue_closed, session.ended.turns_taken) == (
        EndReason.QUEUE_EMPTY,
        True,
        2,
    )


def test_a_member_not_in_the_queue_cannot_leave_it():
    with pytest.raises(NotInQueue):
        new_session().leave(READER_A)


def test_the_reader_can_join_again_for_another_turn():
    session = reading_a_from_60()
    assert session.join(READER_A, VOICE_ID) == 1
    assert session.advance(at(250)) == started(READER_A, 250, 430)


# --- Features 8, 9 and 11: turns, the buffer and the heads-up -----------------


def test_the_first_reader_is_warned_only_once():
    session = started_session()
    assert session.advance(at(40)) == warned(READER_A, 60)
    assert session.advance(at(41)) == []


def test_a_turn_starts_when_due_and_lasts_the_time_per_reader():
    session = started_session()
    session.advance(at(40))
    assert session.advance(at(60)) == started(READER_A, 60, 240)
    assert session.queue == []
    assert session.turns_taken == 1


def test_turns_are_10_seconds_apart_and_the_next_reader_is_warned_20_seconds_before():
    session = reading_a_from_60(others=[READER_B])
    assert session.advance(at(229)) == []
    assert session.advance(at(230)) == warned(READER_B, 250)
    assert session.advance(at(240)) == []
    assert session.current is None  # the 10 seconds between turns
    assert session.advance(at(249.9)) == []
    assert session.advance(at(250)) == started(READER_B, 250, 430)


def test_a_member_who_joins_after_the_heads_up_time_is_warned_at_once():
    session = reading_a_from_60()
    session.advance(at(235))
    session.join(READER_B, VOICE_ID)
    assert session.advance(at(235)) == warned(READER_B, 250)


def test_a_member_who_joins_between_turns_reads_next():
    session = reading_a_from_60()
    session.advance(at(240))
    session.join(READER_B, VOICE_ID)
    assert session.advance(at(245)) == warned(READER_B, 250)
    assert session.advance(at(250)) == started(READER_B, 250, 430)


def test_when_the_warned_reader_leaves_the_next_in_line_is_warned():
    session = reading_a_from_60(others=[READER_B, READER_C])
    assert session.advance(at(230)) == warned(READER_B, 250)
    session.leave(READER_B)
    assert session.advance(at(232)) == warned(READER_C, 250)
    assert session.advance(at(250)) == started(READER_C, 250, 430)


def test_a_warned_reader_who_leaves_and_comes_back_first_is_warned_again():
    session = reading_a_from_60(others=[READER_B])
    session.advance(at(230))
    session.leave(READER_B)
    session.join(READER_B, VOICE_ID)
    assert session.advance(at(231)) == warned(READER_B, 250)


def test_a_late_call_still_gives_the_reader_their_full_time():
    session = started_session()
    assert session.advance(at(70)) == started(READER_A, 70, 250)


def test_next_due_is_the_next_heads_up_turn_end_or_turn_start():
    session = reading_a_from_60()
    assert session.next_due(at(100)) == at(230)  # heads-up time for the next turn
    assert session.next_due(at(231)) == at(240)  # the end of this turn
    session.advance(at(240))
    assert session.next_due(at(240)) == at(250)  # the next turn


# --- Readers who aren't there, and turns ended early -------------------------


def test_a_reader_not_in_the_voice_channel_when_their_turn_is_due_is_skipped():
    session = started_session(readers=(READER_A, READER_B))
    assert session.advance(at(40), in_voice={READER_B}) == warned(READER_A, 60)  # told anyway
    assert session.advance(at(60), in_voice={READER_B}) == [
        ReaderSkipped(READER_A),
        *started(READER_B, 60, 240),
    ]
    assert session.queue == []


def test_the_session_ends_when_nobody_in_the_queue_is_in_the_voice_channel():
    session = started_session(readers=(READER_A, READER_B))
    session.advance(at(40))
    assert session.advance(at(60), in_voice=set()) == [
        ReaderSkipped(READER_A),
        ReaderSkipped(READER_B),
        WaitingForReaders(ends_at=at(360)),
    ]
    session.advance(at(360), in_voice=set())
    assert session.ended is not None and session.ended.reason == EndReason.QUEUE_EMPTY


def test_readers_who_are_there_are_not_skipped():
    session = started_session()
    session.advance(at(40))
    assert session.advance(at(60), in_voice={READER_A}) == started(READER_A, 60, 240)


def test_the_reader_can_finish_early_and_the_next_turn_starts_10_seconds_later():
    session = reading_a_from_60(others=[READER_B])
    assert session.end_turn(READER_A, at(100)) == READER_A
    assert session.current is None
    assert session.next_turn_at == at(110)
    assert session.advance(at(100)) == warned(READER_B, 110)  # told at once
    assert session.advance(at(110)) == started(READER_B, 110, 290)


def test_the_moderator_can_skip_the_reader():
    session = reading_a_from_60()
    assert session.end_turn(MODERATOR_ID, at(70)) == READER_A
    assert session.advance(at(80)) == [WaitingForReaders(ends_at=at(380))]  # nobody is next


def test_nobody_else_can_end_the_turn():
    session = reading_a_from_60(others=[READER_B])
    with pytest.raises(NotTheReader):
        session.end_turn(READER_B, at(100))
    assert session.current is not None


def test_there_is_no_turn_to_end_between_turns():
    session = started_session()
    with pytest.raises(NoTurnToEnd):
        session.end_turn(MODERATOR_ID, at(50))


# --- Pausing ------------------------------------------------------------------


def test_a_session_cannot_be_paused_before_it_starts():
    session = new_session()
    with pytest.raises(NotStartedYet):
        session.set_paused(True, at(10))
    assert session.set_paused(False, at(10)) is False  # nothing to resume


def test_nothing_happens_while_the_session_is_paused():
    session = reading_a_from_60(others=[READER_B])
    assert session.set_paused(True, at(150)) is True
    assert session.set_paused(True, at(160)) is False  # paused already
    for seconds in (230, 240, 250, 1000):
        assert session.advance(at(seconds)) == []
    assert session.current is not None and session.ended is None
    assert session.next_due(at(1000)) == at(150 + 30 * 60)  # when it resumes by itself


def test_resuming_carries_on_where_the_pause_stopped_everything():
    session = reading_a_from_60(others=[READER_B])
    session.set_paused(True, at(150))  # A has 1:30 left
    assert session.set_paused(False, at(300)) is True  # a pause of 150 seconds
    assert session.current == Turn(reader_id=READER_A, started_at=at(210), ends_at=at(390))
    assert session.ends_at == at(40 + 30 * 60 + 150)
    assert session.advance(at(380)) == warned(READER_B, 400)
    assert session.advance(at(400)) == started(READER_B, 400, 580)


def test_nobody_is_warned_during_a_pause():
    session = reading_a_from_60(others=[READER_B])
    session.set_paused(True, at(225))  # 5 seconds before B would be warned
    assert session.advance(at(235)) == []
    session.set_paused(False, at(300))
    assert session.advance(at(304)) == []
    assert session.advance(at(305)) == warned(READER_B, 325)


def test_a_pause_ends_by_itself_after_30_minutes():
    session = reading_a_from_60()
    session.set_paused(True, at(100))
    assert session.advance(at(100 + 30 * 60 - 1)) == []
    assert session.advance(at(100 + 30 * 60 + 5)) == [PauseTimedOut(READER_A)]
    assert not session.paused
    # It resumed when the 30 minutes were over, so A keeps their 2:20.
    assert session.current == Turn(reader_id=READER_A, started_at=at(60 + 1800), ends_at=at(240 + 1800))


def test_a_turn_ended_during_a_pause_is_followed_10_seconds_after_resuming():
    session = reading_a_from_60(others=[READER_B])
    session.set_paused(True, at(100))
    session.end_turn(MODERATOR_ID, at(120))
    session.set_paused(False, at(200))
    assert session.next_turn_at == at(210)
    assert session.advance(at(200)) == warned(READER_B, 210)


# --- Feature 12, and the session's time ---------------------------------------


def test_with_nobody_in_the_queue_the_session_waits_5_minutes_then_ends():
    session = started_session()
    session.leave(READER_A)
    assert session.advance(at(60)) == [WaitingForReaders(ends_at=at(360))]
    assert session.ended is None
    assert session.next_due(at(60)) == at(360)
    assert session.advance(at(359)) == []  # told only once
    assert session.advance(at(360)) == []
    assert session.ended is not None
    assert (session.ended.reason, session.ended.ended_at, session.ended.turns_taken) == (
        EndReason.QUEUE_EMPTY,
        at(360),
        0,
    )
    assert session.ended.started_at == at(40)
    assert session.next_due(at(360)) is None


def test_the_session_waits_when_a_turn_is_due_and_the_queue_is_empty():
    session = reading_a_from_60()
    session.advance(at(240))
    assert session.advance(at(250)) == [WaitingForReaders(ends_at=at(550))]
    session.advance(at(550))
    assert session.ended is not None
    assert (session.ended.reason, session.ended.turns_taken) == (EndReason.QUEUE_EMPTY, 1)


def test_a_member_who_joins_during_the_wait_is_told_at_once_and_reads_20_seconds_later():
    session = reading_a_from_60()
    session.advance(at(250))
    session.join(READER_B, VOICE_ID)
    assert session.advance(at(300)) == warned(READER_B, 320)
    assert session.waiting_until is None
    assert session.advance(at(320)) == started(READER_B, 320, 500)


def test_the_wait_ends_sooner_when_the_session_has_no_time_left_for_a_turn():
    # 5 minutes from 40: the session's time is up at 340, so a turn fits until 310.
    session = reading_a_from_60(session_minutes=5)
    session.advance(at(250))
    assert session.next_due(at(250)) == at(310)
    session.advance(at(311))
    assert session.ended is not None and session.ended.reason == EndReason.TIME_UP


def test_a_pause_during_the_wait_moves_its_end_later():
    session = reading_a_from_60()
    session.advance(at(250))  # waits until 550
    session.set_paused(True, at(300))
    session.set_paused(False, at(400))
    assert session.waiting_until == at(650)
    session.advance(at(600))
    assert session.ended is None


def test_a_turn_is_cut_short_at_the_end_of_the_session():
    # 5 minutes from 40: the session's time is up at 340.
    session = reading_a_from_60(session_minutes=5, others=[READER_B])
    assert session.advance(at(250)) == started(READER_B, 250, 340)
    session.advance(at(340))
    assert session.ended is not None and session.ended.reason == EndReason.TIME_UP


def test_no_turn_starts_with_less_than_30_seconds_left():
    # 3:45 from 40: A reads from 60 to 240, and the next turn would have 15 seconds.
    session = reading_a_from_60(session_minutes=3.75, others=[READER_B])
    assert session.advance(at(230)) == []  # so B is not warned
    session.advance(at(240))
    assert session.ended is not None and session.ended.reason == EndReason.TIME_UP
    assert session.queue == [READER_B]


def test_nothing_happens_once_the_session_has_ended():
    session = started_session()
    session.end(EndReason.ENDED_BY_MODERATOR, at(50))
    assert session.advance(at(60)) == []
    assert session.ended is not None and session.ended.reason == EndReason.ENDED_BY_MODERATOR


def test_ending_again_keeps_the_first_reason():
    session = new_session()
    first = session.end(EndReason.ENDED_BY_MODERATOR, at(10))
    assert session.end(EndReason.INTERRUPTED, at(20)) is first
    assert first.started_at is None


# --- Features 4 and 5: the moderator ------------------------------------------


def test_the_moderator_can_hand_over_but_not_to_themselves():
    session = new_session()
    with pytest.raises(AlreadyModerator):
        session.hand_over(MODERATOR_ID)
    session.hand_over(READER_A)
    assert session.moderator_id == READER_A


def test_extending_moves_the_end():
    session = started_session()
    session.extend(timedelta(minutes=10))
    assert session.session_time == timedelta(minutes=40)
    assert session.ends_at == at(40 + 40 * 60)


def test_a_session_can_be_extended_before_it_starts():
    session = new_session()
    session.extend(timedelta(minutes=10))
    assert session.session_time == timedelta(minutes=40)
    assert session.ends_at is None
    session.join(READER_A, VOICE_ID)
    session.start(at(40))
    assert session.ends_at == at(40 + 40 * 60)


def test_extending_gives_a_turn_cut_short_its_time_back():
    session = reading_a_from_60(session_minutes=5, others=[READER_B])
    session.advance(at(250))  # B's turn is cut to 90 seconds
    session.extend(timedelta(minutes=10))
    assert session.current == Turn(reader_id=READER_B, started_at=at(250), ends_at=at(430))
    assert session.next_turn_at == at(440)


def test_a_session_lasts_at_most_4_hours_with_its_extensions():
    session = new_session()
    assert session.max_extension == timedelta(hours=3, minutes=30)
    with pytest.raises(InvalidExtension) as refusal:
        session.extend(timedelta(hours=3, minutes=31))
    assert refusal.value.max_extension == timedelta(hours=3, minutes=30)
    session.extend(timedelta(hours=3, minutes=30))
    assert session.max_extension == timedelta(0)


def test_extending_refuses_less_than_a_minute():
    with pytest.raises(InvalidExtension):
        new_session().extend(timedelta(seconds=59))
