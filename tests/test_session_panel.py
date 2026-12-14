"""What the session's card and notices look like (features 4, 8 and 11)."""

import asyncio
from datetime import timedelta

import discord
import pytest

from bot.adapters.driving.discord.ui.messages import format_duration
from bot.adapters.driving.discord.ui.notices import (
    Notice,
    heads_up_notice,
    new_moderator_notice,
    paused_notice,
    queue_notice,
    resumed_notice,
    reader_skipped_notice,
    turn_ended_notice,
    turn_started_notice,
)
from bot.adapters.driving.discord.ui.session_panel import (
    CardButtons,
    SessionPanelView,
    final_embed,
    next_redraw,
    panel_embed,
    queue_text,
    session_countdown,
    timer,
)
from bot.core.domain.reading_session import EndReason, ReaderSkipped, ReaderWarned, SessionEnded, Turn
from bot.core.ports.driving.queries.reading_session import ReadingNow, SessionView
from tests.fakes import CHANNEL_ID, MODERATOR_ID, READER_A, READER_B, VOICE_ID, at

GREEN, YELLOW, RED, BLUE, EMPTY = "🟩", "🟨", "🟥", "🟦", "⬛"


def view(
    *, reading=None, queue=(), turns_taken=0, started=True, queue_open=True, paused_at=None, waiting_until=None
) -> SessionView:
    """The card's view of a 30-minute session opened at 0, and started at 40 unless started is False."""
    return SessionView(
        channel_id=CHANNEL_ID,
        moderator_id=MODERATOR_ID,
        voice_channel_id=VOICE_ID,
        turn_time=timedelta(minutes=3),
        session_time=timedelta(minutes=30),
        start_by=at(15 * 60),
        started_at=at(40) if started else None,
        ends_at=at(40 + 30 * 60) if started else None,
        reading=reading,
        next_turn_at=at(60) if started else None,
        queue=queue,
        queue_open=queue_open,
        waiting_until=waiting_until,
        paused_at=paused_at,
        resumes_by=paused_at + timedelta(minutes=30) if paused_at is not None else None,
        turns_taken=turns_taken,
    )


@pytest.mark.parametrize(
    ("duration", "text"),
    [
        (timedelta(0), "0:00"),
        (timedelta(seconds=4.2), "0:05"),
        (timedelta(minutes=3), "3:00"),
        (timedelta(minutes=1, seconds=30), "1:30"),
        (timedelta(hours=1, minutes=5, seconds=9), "1:05:09"),
        (timedelta(seconds=-3), "0:00"),
    ],
)
def test_durations_show_as_minutes_and_seconds(duration, text):
    assert format_duration(duration) == text


@pytest.mark.parametrize(
    ("seconds_left", "bar", "clock", "colour"),
    [
        (180, GREEN * 10, "3:00", discord.Colour.green()),
        (175, GREEN * 10, "2:55", discord.Colour.green()),
        (95, GREEN * 6 + EMPTY * 4, "1:35", discord.Colour.green()),
        (90, YELLOW * 5 + EMPTY * 5, "1:30", discord.Colour.gold()),
        (40, YELLOW * 3 + EMPTY * 7, "0:40", discord.Colour.gold()),
        (36, RED * 2 + EMPTY * 8, "0:36", discord.Colour.red()),
        (5, RED + EMPTY * 9, "0:05", discord.Colour.red()),
        (0, EMPTY * 10, "0:00", discord.Colour.red()),
        (-3, EMPTY * 10, "0:00", discord.Colour.red()),
    ],
)
def test_the_readers_timer_shrinks_and_changes_colour(seconds_left, bar, clock, colour):
    started, ends = at(0), at(180)
    assert timer(started, ends, ends - timedelta(seconds=seconds_left)) == (f"{bar}  **{clock}** left", colour)


def test_the_sessions_countdown_shrinks_in_blue_and_says_when_it_ends():
    ends = at(40 + 30 * 60)
    assert session_countdown(timedelta(minutes=30), ends, at(40)) == (
        f"{BLUE * 10}  **30:00** left, until <t:{int(ends.timestamp())}:t>"
    )
    assert session_countdown(timedelta(minutes=30), ends, ends - timedelta(minutes=7, seconds=30)).startswith(
        f"{BLUE * 3 + EMPTY * 7}  **7:30** left"
    )
    assert session_countdown(timedelta(minutes=30), ends, ends + timedelta(seconds=3)).startswith(
        f"{EMPTY * 10}  **0:00** left"
    )


def test_before_the_start_the_card_shows_the_sessions_time_and_when_it_is_cancelled():
    embed = panel_embed(view(started=False, queue=(READER_A,)), at(10))
    session_time, waiting, queue = embed.fields
    assert session_time.name == "Session time"
    assert session_time.value.startswith("**30:00**. It starts counting down when the moderator clicks")
    assert waiting.name == "Waiting to start"
    assert waiting.value.startswith(f"Join <#{VOICE_ID}>, then the queue, to read.")
    assert f"<t:{int(at(15 * 60).timestamp())}:R>, it's cancelled." in waiting.value
    assert queue.value == f"1. <@{READER_A}>"
    assert embed.colour == discord.Colour.blurple()


def test_the_card_shows_the_sessions_time_left_the_reader_and_their_timer():
    reading = ReadingNow(reader_id=READER_A, started_at=at(60), ends_at=at(240))
    embed = panel_embed(view(reading=reading, queue=(READER_B,), turns_taken=1), at(150))  # half left
    session_time, now_reading, queue = embed.fields
    assert session_time.name == "Session time left"
    assert session_time.value.startswith(f"{BLUE * 10}  **28:10** left")
    assert now_reading.value == f"<@{READER_A}>\n{YELLOW * 5 + EMPTY * 5}  **1:30** left"
    assert queue.name == "Queue (1)"
    assert queue.value == f"1. <@{READER_B}>"
    assert embed.colour == discord.Colour.gold()
    assert embed.description == (
        f"**Moderator:** <@{MODERATOR_ID}>\n**Voice channel:** <#{VOICE_ID}>\n**Time for each reader:** 3:00"
    )


def test_before_the_first_turn_the_card_says_when_it_starts():
    [_, now_reading, queue] = panel_embed(view(), at(45)).fields
    assert now_reading.value.startswith("Nobody yet. The first turn starts <t:")
    assert queue.value.startswith("Empty.")


def test_between_turns_the_card_says_when_the_next_starts():
    [_, now_reading, _] = panel_embed(view(turns_taken=2), at(45)).fields
    assert now_reading.value.startswith("Nobody. The next turn starts <t:")


def _custom_ids(panel_view):
    return [item.custom_id for item in panel_view.children]


def _rows(panel_view):
    rows: dict[int, list] = {}
    for item in panel_view.children:
        rows.setdefault(item.row, []).append(item)
    return [rows[row] for row in sorted(rows)]


def test_a_paused_card_stands_still_and_says_when_it_resumes_by_itself():
    reading = ReadingNow(reader_id=READER_A, started_at=at(60), ends_at=at(240))
    paused = view(reading=reading, turns_taken=1, paused_at=at(150))
    embed = panel_embed(paused, at(400))  # long after the pause: nothing has moved
    assert embed.title == "📖 Reading practice (paused)"
    assert embed.colour == discord.Colour.light_grey()
    session_time, now_reading, _ = embed.fields
    assert session_time.value.startswith(f"{BLUE * 10}  **28:10** left, ⏸ paused\nIt resumes by itself <t:")
    assert now_reading.value == f"<@{READER_A}>\n{YELLOW * 5 + EMPTY * 5}  **1:30** left"


def test_a_paused_card_between_turns_says_when_the_next_turn_starts_after_resuming():
    [_, now_reading, _] = panel_embed(view(turns_taken=1, paused_at=at(52)), at(400)).fields
    assert now_reading.value == "Nobody. The next turn starts 0:08 after the session resumes."
    [_, now_reading, _] = panel_embed(view(turns_taken=1, paused_at=at(61)), at(400)).fields
    assert now_reading.value == "Nobody. The next turn starts as soon as the session resumes."


def test_a_paused_card_has_resume_in_place_of_pause():
    async def build():
        return SessionPanelView(CardButtons(started=True, paused=True))

    ids = _custom_ids(asyncio.run(build()))
    assert "reading:resume" in ids and "reading:pause" not in ids
    assert "reading:next" in ids  # the moderator can skip a reader during a pause


def test_the_card_has_start_session_before_the_start_and_next_reader_after():
    async def build():
        return (
            SessionPanelView(CardButtons(started=False)),
            SessionPanelView(CardButtons(started=True)),
            SessionPanelView(),
        )

    waiting, started, registered = asyncio.run(build())
    assert _custom_ids(waiting) == [
        "reading:join",
        "reading:leave",
        "reading:close",
        "reading:start",
        "reading:extend",
        "reading:transfer",
        "reading:end",
    ]
    assert _custom_ids(started) == [
        "reading:join",
        "reading:leave",
        "reading:next",
        "reading:close",
        "reading:pause",
        "reading:extend",
        "reading:transfer",
        "reading:end",
    ]
    # The view registered for clicks on any card has every button.
    assert set(_custom_ids(registered)) == {
        *_custom_ids(waiting),
        *_custom_ids(started),
        "reading:reopen",
        "reading:resume",
    }
    assert registered.is_persistent()
    # Two rows on a card: the queue and turns, then the moderator's.
    assert [[item.custom_id for item in row] for row in _rows(started)] == [
        ["reading:join", "reading:leave", "reading:next", "reading:close"],
        ["reading:pause", "reading:extend", "reading:transfer", "reading:end"],
    ]


def test_a_closed_queue_shows_on_the_card_with_reopen_queue_and_join_queue_greyed_out():
    async def build():
        return SessionPanelView(CardButtons(started=True, queue_open=False))

    buttons = asyncio.run(build())
    assert "reading:reopen" in _custom_ids(buttons) and "reading:close" not in _custom_ids(buttons)
    assert [item.disabled for item in buttons.children if item.custom_id == "reading:join"] == [True]
    [*_, queue] = panel_embed(view(queue=(READER_A,), queue_open=False), at(45)).fields
    assert queue.name == "Queue (1) 🔒 closed: nobody else can join"
    assert queue.value == f"1. <@{READER_A}>"
    [*_, empty] = panel_embed(view(queue_open=False), at(45)).fields
    assert empty.value == "Empty, and closed."


def test_while_the_queue_is_empty_the_card_says_when_the_session_ends():
    [_, now_reading, _] = panel_embed(view(turns_taken=1, waiting_until=at(550)), at(300)).fields
    assert now_reading.value == (
        "Nobody: the queue is empty. Click **Join queue** to read. Unless someone joins, "
        f"the session ends <t:{int(at(550).timestamp())}:R>."
    )
    paused = view(turns_taken=1, waiting_until=at(550), paused_at=at(300))
    [_, now_reading, _] = panel_embed(paused, at(900)).fields
    assert now_reading.value.endswith("the session ends 4:10 after it resumes.")


def test_a_long_queue_is_cut_short():
    text = queue_text(tuple(range(1, 26)))
    assert text.splitlines()[-2:] == ["20. <@20>", "…and 5 more"]


def test_the_notices_mention_the_members_they_are_for():
    turn = Turn(reader_id=READER_A, started_at=at(60), ends_at=at(240))
    assert turn_started_notice(turn) == Notice(
        text=f"📖 <@{READER_A}>, it's your turn to read! You have **3:00**.", mention_ids=(READER_A,)
    )
    heads_up = heads_up_notice(ReaderWarned(reader_id=READER_B, turn_starts_at=at(250)))
    assert heads_up.text.startswith(f"⏰ <@{READER_B}>, you're reading next! Your turn starts <t:")
    assert heads_up.mention_ids == (READER_B,)
    handed_over = new_moderator_notice(READER_A, MODERATOR_ID)
    assert f"<@{READER_A}> is now the moderator" in handed_over.text
    assert f"taking over from <@{MODERATOR_ID}>" in handed_over.text
    assert handed_over.mention_ids == (READER_A,)  # not the moderator who handed over


def test_a_turn_ended_early_or_skipped_is_shown_without_mentioning_anyone():
    assert turn_ended_notice(READER_A, READER_A) == Notice(
        text=f"✅ <@{READER_A}> finished reading.", mention_ids=()
    )
    assert turn_ended_notice(READER_A, MODERATOR_ID) == Notice(
        text=f"⏭ <@{MODERATOR_ID}> skipped <@{READER_A}>'s turn.", mention_ids=()
    )
    assert reader_skipped_notice(ReaderSkipped(READER_B)) == Notice(
        text=f"⏭ <@{READER_B}> isn't in the voice channel, so their turn was skipped.", mention_ids=()
    )


def test_closing_and_reopening_the_queue_is_shown_without_mentioning_anyone():
    assert queue_notice(False) == Notice(
        text="🔒 The moderator closed the queue: nobody else can join it.", mention_ids=()
    )
    assert queue_notice(True).text.startswith("🔓 The moderator reopened the queue")


def test_pausing_and_resuming_is_shown_and_the_reader_is_told_to_carry_on():
    assert paused_notice() == Notice(
        text="⏸ The moderator paused the session: the timers have stopped.", mention_ids=()
    )
    assert resumed_notice(READER_A, timed_out=False) == Notice(
        text=f"▶ The moderator resumed the session. <@{READER_A}>, carry on reading!",
        mention_ids=(READER_A,),
    )
    assert resumed_notice(None, timed_out=True) == Notice(
        text="▶ The pause has lasted its longest, so the session has resumed.", mention_ids=()
    )


def test_two_notices_at_once_show_and_mention_both():
    first = Notice(text="one", mention_ids=(READER_A,))
    assert first.and_then(Notice(text="two", mention_ids=(READER_B,))) == Notice(
        text="one\ntwo", mention_ids=(READER_A, READER_B)
    )


@pytest.mark.parametrize(
    ("reason", "says"),
    [
        (EndReason.TIME_UP, "Time's up!"),
        (EndReason.QUEUE_EMPTY, "Nobody joined the queue in the 5 minutes after it emptied"),
        (EndReason.ENDED_BY_MODERATOR, f"<@{MODERATOR_ID}> ended the session."),
        (EndReason.INTERRUPTED, "The session has ended."),
    ],
)
def test_the_summary_says_why_the_session_ended(reason, says):
    ended = SessionEnded(
        reason=reason, moderator_id=MODERATOR_ID, turns_taken=4, started_at=at(40), ended_at=at(794)
    )
    embed = final_embed(ended)
    assert says in (embed.description or "")
    assert [(field.name, field.value) for field in embed.fields] == [("Turns read", "4"), ("Lasted", "12:34")]


@pytest.mark.parametrize(
    ("reason", "says"),
    [
        (EndReason.NOT_STARTED, "The moderator didn't start the session within 15 minutes"),
        (EndReason.ENDED_BY_MODERATOR, f"<@{MODERATOR_ID}> cancelled the session before it started."),
        (EndReason.INTERRUPTED, "The session has ended."),
    ],
)
def test_the_summary_of_a_session_that_never_started_has_no_details(reason, says):
    ended = SessionEnded(reason=reason, moderator_id=MODERATOR_ID, turns_taken=0, started_at=None, ended_at=at(900))
    embed = final_embed(ended)
    assert (embed.description or "").startswith(says)
    assert embed.fields == []


def test_the_summary_says_when_a_closed_queue_was_read_to_the_end():
    ended = SessionEnded(
        reason=EndReason.QUEUE_EMPTY,
        moderator_id=MODERATOR_ID,
        turns_taken=3,
        started_at=at(40),
        ended_at=at(600),
        queue_closed=True,
    )
    assert (final_embed(ended).description or "").startswith(
        "The queue was closed, and nobody in it was left to read, so the session ended."
    )


def test_a_summary_without_details_still_says_it_ended():
    embed = final_embed(None)
    assert (embed.description or "").startswith("The session has ended.")
    assert embed.fields == []


@pytest.mark.parametrize(
    ("seconds_left", "redraw_left"),
    [(180, 175), (177.5, 175), (175.01, 175), (175, 170), (6, 5), (5, None), (2, None)],
)
def test_the_timer_is_redrawn_on_whole_steps_before_the_end(seconds_left, redraw_left):
    ends = at(1000)
    redraw = next_redraw(ends, ends - timedelta(seconds=seconds_left))
    expected = None if redraw_left is None else ends - timedelta(seconds=redraw_left)
    assert redraw == expected
