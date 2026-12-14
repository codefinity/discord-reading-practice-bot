"""The Discord side of a running session: the card, its notices, keeping it at the bottom, and the summary.

The runner is driven one step at a time here, with a fake channel, instead of
waiting for its timers. Times are in seconds after T0, when the session is
opened; the moderator starts it at 40 (see test_timeline.py).
"""

import asyncio
import itertools
from types import SimpleNamespace

import discord
import pytest

from bot.adapters.driving.discord.session_runner import SessionRunner
from bot.adapters.driving.discord.ui.notices import (
    new_moderator_notice,
    paused_notice,
    queue_notice,
    resumed_notice,
    turn_ended_notice,
)
from bot.core.domain.reading_session import EndReason
from bot.core.ports.driving.commands.moderator_controls import (
    ModeratorRequest,
    SetPausedRequest,
    SetQueueOpenRequest,
)
from bot.core.ports.driving.commands.reading_session import ReaderRequest
from tests.fakes import CHANNEL_ID, MODERATOR_ID, READER_A, READER_B, begin, join, open_session

_ids = itertools.count(1)  # Discord's IDs grow with time


def http_error(error_class, status):
    return error_class(SimpleNamespace(status=status, reason="refused"), "refused")


class FakeMessage:
    def __init__(self, content, embed, view):
        self.id = next(_ids)
        self.content = content
        self.embed = embed
        self.view = view
        self.edits = 0
        self.deleted = False

    async def edit(self, **changes):
        if self.deleted:
            raise http_error(discord.NotFound, 404)
        self.edits += 1
        for name, value in changes.items():
            setattr(self, name, value)

    async def delete(self):
        self.deleted = True


class FakeChannel:
    def __init__(self):
        self.sent: list[FakeMessage] = []
        self.send_error: Exception | None = None

    async def send(self, content=None, *, embed=None, view=None, allowed_mentions=None):
        if self.send_error is not None:
            raise self.send_error
        message = FakeMessage(content, embed, view)
        message.allowed_mentions = allowed_mentions
        self.sent.append(message)
        return message

    @property
    def shown(self) -> list[FakeMessage]:
        return [message for message in self.sent if not message.deleted]


def someone_posts(runner):
    """Another member posts a message in the channel."""
    runner.message_posted(next(_ids))


def mentioned(message):
    users = message.allowed_mentions.users
    return [] if users is False else [user.id for user in users]


def buttons(message):
    return [item.custom_id for item in message.view.children]


@pytest.fixture
def run(clock, monkeypatch):
    """Run a coroutine with Discord's clock showing the fake clock's time."""
    monkeypatch.setattr(discord.utils, "utcnow", lambda: clock.time)
    loop = asyncio.new_event_loop()
    yield loop.run_until_complete
    loop.close()


@pytest.fixture
def channel():
    return FakeChannel()


@pytest.fixture
def runner(use_cases, channel, clock, run):
    """A runner for a session just opened at 0, with its card posted."""
    open_session(use_cases)
    done = []
    session_runner = SessionRunner(
        use_cases=use_cases, channel_id=CHANNEL_ID, channel=channel, on_done=done.append
    )
    session_runner.done = done
    view = run(use_cases.get_session.execute(CHANNEL_ID))
    run(session_runner.post_card(view))
    return session_runner


def step(runner, clock, run, seconds):
    clock.set(seconds)
    return run(runner._step())


@pytest.fixture
def started(runner, use_cases, clock, run):
    """The runner's session, started at 40 with READER_A in the queue, and the card brought up to date."""
    join(use_cases, READER_A)
    begin(use_cases, clock, 40)
    step(runner, clock, run, 40)
    return runner


# --- The card -----------------------------------------------------------------


def test_the_card_is_posted_without_mentioning_anyone_and_with_a_start_button(runner, channel):
    [card] = channel.sent
    assert card.content is None
    assert card.embed.title == "📖 Reading practice"
    assert card.embed.fields[0].name == "Session time"
    assert mentioned(card) == []
    assert "reading:start" in buttons(card)


def test_a_change_redraws_the_card_once(runner, channel, use_cases, clock, run):
    [card] = channel.sent
    join(use_cases, READER_A)
    step(runner, clock, run, 5)
    assert card.edits == 1
    assert card.embed.fields[2].value == f"1. <@{READER_A}>"
    step(runner, clock, run, 5)
    assert card.edits == 1  # nothing changed, so no edit
    assert channel.shown == [card]


def test_starting_posts_the_card_again_with_the_countdown_and_mentions_the_first_reader(
    started, channel
):
    first_card, card = channel.sent
    assert first_card.deleted
    assert card.content.startswith(f"⏰ <@{READER_A}>, you're reading next!")
    assert mentioned(card) == [READER_A]
    assert "reading:start" not in buttons(card)
    assert card.embed.fields[0].name == "Session time left"
    assert "**30:00** left" in card.embed.fields[0].value


def test_a_turn_gets_a_new_card_that_mentions_the_reader_then_the_timers_count_down(
    started, channel, clock, run
):
    heads_up_card = channel.sent[-1]
    step(started, clock, run, 60)
    assert heads_up_card.deleted
    [card] = channel.shown
    assert card.content == f"📖 <@{READER_A}>, it's your turn to read! You have **3:00**."
    assert mentioned(card) == [READER_A]
    assert card.embed.fields[1].value.endswith("**3:00** left")

    step(started, clock, run, 65)  # the timers are redrawn, without a new mention
    assert channel.shown == [card]
    assert card.embed.fields[1].value.endswith("**2:55** left")
    assert "**29:35** left" in card.embed.fields[0].value  # 1840 - 65 seconds


def test_a_deleted_card_is_posted_again(runner, channel, use_cases, clock, run):
    [card] = channel.sent
    run(card.delete())
    join(use_cases, READER_A)
    step(runner, clock, run, 5)
    [new_card] = channel.shown
    assert new_card is not card and new_card.content is None


# --- Keeping the card at the bottom of the channel ----------------------------


def test_a_message_from_someone_else_moves_the_card_below_it_at_most_every_2_seconds(
    started, channel, clock, run
):
    step(started, clock, run, 60)  # the turn's card is posted at 60
    [card] = channel.shown
    someone_posts(started)
    assert started._wake.is_set()  # the runner acts at once
    step(started, clock, run, 61)
    assert channel.shown == [card]  # too soon after the last post
    step(started, clock, run, 62)
    [new_card] = channel.shown
    assert new_card is not card
    # The notice stays, but its reader is not mentioned again.
    assert new_card.content == card.content
    assert mentioned(new_card) == []


def test_the_card_stays_where_it_is_while_nobody_else_posts(started, channel, clock, run):
    step(started, clock, run, 60)
    [card] = channel.shown
    for seconds in (65, 70, 75):
        step(started, clock, run, seconds)
    assert channel.shown == [card]


def test_a_notice_moves_the_card_down_at_once_to_mention_its_member(runner, channel, clock, run):
    runner.notify(new_moderator_notice(READER_A, MODERATOR_ID))
    step(runner, clock, run, 1)  # even within 2 seconds of the last post
    first_card, card = channel.sent
    assert first_card.deleted
    assert f"<@{READER_A}> is now the moderator" in card.content
    assert mentioned(card) == [READER_A]


def test_a_reader_skipped_for_not_being_there_is_shown_with_the_next_turn(
    started, channel, use_cases, clock, run, voice
):
    join(use_cases, READER_B)
    voice.leave(READER_A)
    step(started, clock, run, 60)
    card = channel.sent[-1]
    assert card.content == (
        f"⏭ <@{READER_A}> isn't in the voice channel, so their turn was skipped.\n"
        f"📖 <@{READER_B}>, it's your turn to read! You have **3:00**."
    )
    assert mentioned(card) == [READER_B]


def test_a_turn_ended_early_is_shown_with_the_heads_up_for_the_next_reader(
    started, channel, use_cases, clock, run
):
    step(started, clock, run, 60)  # A reads
    join(use_cases, READER_B)
    clock.set(100)
    run(use_cases.end_turn.execute(ReaderRequest(CHANNEL_ID, READER_A)))
    started.notify(turn_ended_notice(READER_A, READER_A))
    step(started, clock, run, 100)
    card = channel.sent[-1]
    assert card.content.startswith(f"✅ <@{READER_A}> finished reading.\n⏰ <@{READER_B}>, you're reading next!")
    assert mentioned(card) == [READER_B]
    assert card.embed.fields[1].value.startswith("Nobody. The next turn starts <t:")


def test_closing_the_queue_posts_the_card_again_with_reopen_queue(started, channel, use_cases, clock, run):
    old_card = channel.sent[-1]
    run(use_cases.set_queue_open.execute(SetQueueOpenRequest(CHANNEL_ID, MODERATOR_ID, False)))
    started.notify(queue_notice(False))
    step(started, clock, run, 41)
    card = channel.sent[-1]
    assert old_card.deleted
    assert card.content == "🔒 The moderator closed the queue: nobody else can join it."
    assert mentioned(card) == []
    assert "reading:reopen" in buttons(card) and "reading:close" not in buttons(card)


def test_a_paused_session_shows_resume_and_stops_redrawing_then_resuming_mentions_the_reader(
    started, channel, use_cases, clock, run
):
    step(started, clock, run, 60)  # A reads
    clock.set(100)
    run(use_cases.set_paused.execute(SetPausedRequest(CHANNEL_ID, MODERATOR_ID, True)))
    started.notify(paused_notice())
    step(started, clock, run, 100)
    card = channel.sent[-1]
    assert card.embed.title == "📖 Reading practice (paused)"
    assert card.content.startswith("⏸ The moderator paused the session")
    assert "reading:resume" in buttons(card) and "reading:pause" not in buttons(card)
    assert started._countdown_ends_at is None  # no redraws while the timers stand still
    step(started, clock, run, 500)
    assert card.edits == 0 and channel.shown == [card]

    clock.set(600)
    run(use_cases.set_paused.execute(SetPausedRequest(CHANNEL_ID, MODERATOR_ID, False)))
    started.notify(resumed_notice(READER_A, timed_out=False))
    step(started, clock, run, 600)
    card = channel.sent[-1]
    assert card.content == f"▶ The moderator resumed the session. <@{READER_A}>, carry on reading!"
    assert mentioned(card) == [READER_A]
    assert card.embed.fields[1].value.endswith("**2:20** left")  # as at the pause, at 100


def test_a_pause_that_times_out_resumes_and_says_so(started, channel, use_cases, clock, run):
    step(started, clock, run, 60)
    clock.set(100)
    run(use_cases.set_paused.execute(SetPausedRequest(CHANNEL_ID, MODERATOR_ID, True)))
    step(started, clock, run, 100 + 30 * 60)
    card = channel.sent[-1]
    assert card.content.startswith("▶ The pause has lasted its longest, so the session has resumed.")
    assert mentioned(card) == [READER_A]
    assert "reading:pause" in buttons(card)


def test_a_failed_post_keeps_the_mentions_for_the_next_try(runner, channel, use_cases, clock, run):
    join(use_cases, READER_A)
    begin(use_cases, clock, 40)
    channel.send_error = http_error(discord.HTTPException, 500)
    with pytest.raises(discord.HTTPException):
        step(runner, clock, run, 40)  # the runner logs it, and tries again
    channel.send_error = None
    step(runner, clock, run, 45)
    card = channel.sent[-1]
    assert card.content.startswith(f"⏰ <@{READER_A}>, you're reading next!")
    assert mentioned(card) == [READER_A]


# --- The end ------------------------------------------------------------------


def test_the_card_turns_into_the_summary_when_the_moderator_ends_the_session(
    started, channel, use_cases, clock, run
):
    card = channel.sent[-1]
    clock.set(50)
    run(use_cases.end_session.execute(ModeratorRequest(CHANNEL_ID, MODERATOR_ID)))
    assert step(started, clock, run, 51) is True
    assert card.view is None and card.content is None
    assert card.embed.title == "📖 Reading practice has ended"
    assert f"<@{MODERATOR_ID}> ended the session." in card.embed.description


def test_the_summary_is_posted_at_the_bottom_if_the_card_is_not(started, channel, use_cases, clock, run):
    card = channel.sent[-1]
    someone_posts(started)
    clock.set(41)
    run(use_cases.end_session.execute(ModeratorRequest(CHANNEL_ID, MODERATOR_ID)))
    assert step(started, clock, run, 41) is True
    assert card.deleted
    [summary] = channel.shown
    assert summary.embed.title == "📖 Reading practice has ended"
    assert summary.view is None


def test_a_session_cancelled_before_it_starts_says_so(runner, channel, use_cases, clock, run):
    [card] = channel.sent
    run(use_cases.end_session.execute(ModeratorRequest(CHANNEL_ID, MODERATOR_ID)))
    assert step(runner, clock, run, 30) is True
    assert f"<@{MODERATOR_ID}> cancelled the session before it started." in card.embed.description


def test_a_session_not_started_within_15_minutes_is_cancelled(runner, channel, clock, run):
    [card] = channel.sent
    assert step(runner, clock, run, 15 * 60 - 1) is False
    assert step(runner, clock, run, 15 * 60) is True
    assert "didn't start the session within 15 minutes" in card.embed.description


def test_with_nobody_in_the_queue_the_session_waits_5_minutes_then_ends(started, channel, use_cases, clock, run):
    run(use_cases.leave_queue.execute(ReaderRequest(CHANNEL_ID, READER_A)))
    assert step(started, clock, run, 60) is False
    card = channel.sent[-1]
    assert card.content.startswith("⏳ The queue is empty. Click **Join queue** to read: the session ends <t:")
    assert mentioned(card) == []
    assert step(started, clock, run, 360) is True
    assert "Nobody joined the queue in the 5 minutes after it emptied" in card.embed.description


def test_a_session_the_bot_can_no_longer_post_in_is_aborted(runner, channel, use_cases, clock, run, history):
    [card] = channel.sent
    join(use_cases, READER_A)
    begin(use_cases, clock, 40)
    channel.send_error = http_error(discord.Forbidden, 403)
    assert step(runner, clock, run, 40) is False  # mentioning the first reader fails: the session is aborted
    assert step(runner, clock, run, 40) is True
    assert run(use_cases.get_session.execute(CHANNEL_ID)) is None
    assert list(history.ended.values()) == [EndReason.INTERRUPTED]
    # The old card shows the end, so nobody keeps clicking its buttons.
    assert card.view is None and card.embed.title == "📖 Reading practice has ended"


def test_the_runner_stops_and_says_so_once_the_session_has_ended(runner, use_cases, clock, run):
    run(use_cases.end_session.execute(ModeratorRequest(CHANNEL_ID, MODERATOR_ID)))

    async def run_to_the_end():
        runner.start()
        await asyncio.wait_for(runner._task, timeout=5)

    run(run_to_the_end())
    assert runner.done == [runner]
