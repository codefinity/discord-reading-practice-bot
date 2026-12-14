"""Discord UI for a session's card: what it shows, and the buttons on it.

The card is posted in the channel where /readingpractice was used, and kept
at the bottom of the channel (see session_runner.py). Before the session
starts, it shows the session's voice channel, its times and the queue. Once
the moderator clicks Start session, it shows the session's time counting
down, who is reading with a timer that shrinks (feature 8), and the queue.
While the session runs it is redrawn every COUNTDOWN_STEP seconds; while the
moderator has paused it, both timers stand still. When the
session ends it turns into a summary.

The buttons have fixed custom IDs, and act on the session of the channel the
card is in. Everyone can click every button: the use cases refuse a
moderator's button clicked by anyone else.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, cast

import discord

from bot.adapters.driving.discord.ui.messages import (
    client_of,
    format_duration,
    refuse,
    reply,
    report_failure,
)
from bot.adapters.driving.discord.ui.moderator_controls import (
    end_session,
    open_extend_popup,
    open_moderator_picker,
    set_paused,
    set_queue_open,
    start_session,
)
from bot.adapters.driving.discord.ui.notices import turn_ended_notice
from bot.core.domain.errors import DomainError
from bot.core.domain.reading_session import (
    EMPTY_QUEUE_WAIT,
    HEADS_UP_TIME,
    START_TIME_LIMIT,
    TURN_BUFFER,
    EndReason,
    SessionEnded,
)
from bot.core.ports.driving.commands.reading_session import ReaderRequest
from bot.core.ports.driving.queries.reading_session import SessionView

# How often the timers are redrawn. Discord limits how often a bot can edit
# messages, so they cannot be redrawn every second. The times shown with
# Discord timestamps (<t:...:R>) count down by themselves in between.
COUNTDOWN_STEP = 5  # seconds
BAR_LENGTH = 10  # squares
# An embed field holds 1024 characters, about 35 mentions.
MAX_LISTED_READERS = 20

EMPTY_SQUARE = "\N{BLACK LARGE SQUARE}"
SESSION_SQUARE = "\N{LARGE BLUE SQUARE}"


def _seconds(duration: timedelta) -> int:
    return int(duration.total_seconds())


def _minutes(duration: timedelta) -> int:
    return int(duration.total_seconds() // 60)


# --- What the card shows ------------------------------------------------------


def _left(length: timedelta, ends_at: datetime, now: datetime) -> tuple[timedelta, float]:
    """The time left, from length down to 0, and the share of length it is (1.0 at the start)."""
    left = min(max(ends_at - now, timedelta(0)), length)
    return left, (left / length if length > timedelta(0) else 0.0)


def _bar(share: float, square: str) -> str:
    filled = min(math.ceil(share * BAR_LENGTH), BAR_LENGTH)
    return square * filled + EMPTY_SQUARE * (BAR_LENGTH - filled)


def timer(started_at: datetime, ends_at: datetime, now: datetime) -> tuple[str, discord.Colour]:
    """Feature 8: the reader's timer at a given moment, a bar of squares and the time left, and its colour.

    The bar shrinks as the time runs out, and turns from green to yellow (half
    the time left) to red (a fifth left).
    """
    left, share = _left(ends_at - started_at, ends_at, now)
    if share > 0.5:
        square, colour = "\N{LARGE GREEN SQUARE}", discord.Colour.green()
    elif share > 0.2:
        square, colour = "\N{LARGE YELLOW SQUARE}", discord.Colour.gold()
    else:
        square, colour = "\N{LARGE RED SQUARE}", discord.Colour.red()
    return f"{_bar(share, square)}  **{format_duration(left)}** left", colour


def session_countdown(session_time: timedelta, ends_at: datetime, now: datetime) -> str:
    """The session's time left at a given moment: a bar of squares, the time left, and when it ends."""
    left, share = _left(session_time, ends_at, now)
    return (
        f"{_bar(share, SESSION_SQUARE)}  **{format_duration(left)}** left, "
        f"until {discord.utils.format_dt(ends_at, 't')}"
    )


def paused_countdown(session_time: timedelta, ends_at: datetime, paused_at: datetime, resumes_by: datetime) -> str:
    """The session's time left while it is paused, and when it resumes by itself."""
    left, share = _left(session_time, ends_at, paused_at)
    return (
        f"{_bar(share, SESSION_SQUARE)}  **{format_duration(left)}** left, \N{DOUBLE VERTICAL BAR} paused\n"
        f"It resumes by itself {discord.utils.format_dt(resumes_by, 'R')}, unless the moderator "
        "resumes it sooner."
    )


def queue_text(queue: tuple[int, ...], queue_open: bool = True) -> str:
    if not queue:
        return "Empty. Click **Join queue** to read." if queue_open else "Empty, and closed."
    lines = [
        f"{place}. <@{member_id}>"
        for place, member_id in enumerate(queue[:MAX_LISTED_READERS], start=1)
    ]
    if len(queue) > MAX_LISTED_READERS:
        lines.append(f"…and {len(queue) - MAX_LISTED_READERS} more")
    return "\n".join(lines)


def panel_embed(view: SessionView, now: datetime) -> discord.Embed:
    """The card as it looks at a given moment."""
    embed = discord.Embed(
        title="\N{OPEN BOOK} Reading practice",
        description=f"**Moderator:** <@{view.moderator_id}>\n"
        f"**Voice channel:** <#{view.voice_channel_id}>\n"
        f"**Time for each reader:** {format_duration(view.turn_time)}",
        colour=discord.Colour.blurple(),
    )
    if view.started_at is None or view.ends_at is None or view.next_turn_at is None:
        embed.add_field(
            name="Session time",
            value=f"**{format_duration(view.session_time)}**. It starts counting down "
            "when the moderator clicks **Start session**.",
            inline=False,
        )
        embed.add_field(
            name="Waiting to start",
            value=f"Join <#{view.voice_channel_id}>, then the queue, to read. The moderator starts "
            "the session when the readers are ready. If they haven't started it "
            f"{discord.utils.format_dt(view.start_by, 'R')}, it's cancelled.",
            inline=False,
        )
    elif view.paused_at is not None and view.resumes_by is not None:
        # Everything stands still at the moment the session was paused.
        embed.title = "\N{OPEN BOOK} Reading practice (paused)"
        embed.colour = discord.Colour.light_grey()
        embed.add_field(
            name="Session time left",
            value=paused_countdown(view.session_time, view.ends_at, view.paused_at, view.resumes_by),
            inline=False,
        )
        if view.reading is not None:
            bar, _ = timer(view.reading.started_at, view.reading.ends_at, view.paused_at)
            reading = f"<@{view.reading.reader_id}>\n{bar}"
        elif view.waiting_until is not None:
            left = format_duration(view.waiting_until - view.paused_at)
            reading = (
                "Nobody: the queue is empty. Unless someone joins, the session ends "
                f"{left} after it resumes."
            )
        else:
            wait = view.next_turn_at - view.paused_at
            when = (
                f"{format_duration(wait)} after the session resumes"
                if wait > timedelta(0)
                else "as soon as the session resumes"
            )
            first = "Nobody yet. The first" if view.turns_taken == 0 else "Nobody. The next"
            reading = f"{first} turn starts {when}."
        embed.add_field(name="Now reading", value=reading, inline=False)
    else:
        embed.add_field(
            name="Session time left",
            value=session_countdown(view.session_time, view.ends_at, now),
            inline=False,
        )
        if view.reading is not None:
            bar, colour = timer(view.reading.started_at, view.reading.ends_at, now)
            embed.colour = colour
            reading = f"<@{view.reading.reader_id}>\n{bar}"
        elif view.waiting_until is not None:
            reading = (
                "Nobody: the queue is empty. Click **Join queue** to read. Unless someone joins, "
                f"the session ends {discord.utils.format_dt(view.waiting_until, 'R')}."
            )
        else:
            starts = discord.utils.format_dt(view.next_turn_at, "R")
            if view.turns_taken == 0:
                reading = f"Nobody yet. The first turn starts {starts}."
            else:
                reading = f"Nobody. The next turn starts {starts}."
        embed.add_field(name="Now reading", value=reading, inline=False)
    queue_name = f"Queue ({len(view.queue)})"
    if not view.queue_open:
        queue_name += " \N{LOCK} closed: nobody else can join"
    embed.add_field(name=queue_name, value=queue_text(view.queue, view.queue_open), inline=False)
    embed.set_footer(
        text=f"The next reader is mentioned {_seconds(HEADS_UP_TIME)} seconds before their turn, "
        f"and turns are {_seconds(TURN_BUFFER)} seconds apart. A reader who isn't in the voice "
        "channel when their turn is due is skipped. If nobody is in the queue when a turn is due, "
        f"the session waits {_minutes(EMPTY_QUEUE_WAIT)} minutes for someone to join, then ends."
    )
    return embed


def final_embed(ended: SessionEnded | None) -> discord.Embed:
    """The summary the card turns into when the session ends. None if the bot doesn't know how."""
    match ended:
        case SessionEnded(reason=EndReason.NOT_STARTED):
            description = (
                f"The moderator didn't start the session within {_minutes(START_TIME_LIMIT)} "
                "minutes, so it was cancelled."
            )
        case SessionEnded(reason=EndReason.ENDED_BY_MODERATOR, started_at=None, moderator_id=moderator_id):
            description = f"<@{moderator_id}> cancelled the session before it started."
        case SessionEnded(reason=EndReason.TIME_UP):
            description = "\N{STOPWATCH} Time's up! Thanks for reading."
        case SessionEnded(reason=EndReason.QUEUE_EMPTY, queue_closed=True):
            description = "The queue was closed, and nobody in it was left to read, so the session ended."
        case SessionEnded(reason=EndReason.QUEUE_EMPTY):
            description = (
                f"Nobody joined the queue in the {_minutes(EMPTY_QUEUE_WAIT)} minutes after it "
                "emptied, so the session ended."
            )
        case SessionEnded(reason=EndReason.ENDED_BY_MODERATOR, moderator_id=moderator_id):
            description = f"<@{moderator_id}> ended the session."
        case _:
            description = "The session has ended."
    embed = discord.Embed(
        title="\N{OPEN BOOK} Reading practice has ended",
        description=description + "\nUse `/readingpractice` to start a new one.",
        colour=discord.Colour.dark_grey(),
    )
    if ended is not None and ended.started_at is not None:
        embed.add_field(name="Turns read", value=str(ended.turns_taken))
        embed.add_field(name="Lasted", value=format_duration(ended.ended_at - ended.started_at))
    return embed


def next_redraw(countdown_ends_at: datetime, now: datetime) -> datetime | None:
    """When to redraw a timer that ends at countdown_ends_at next, or None if it ends first.

    The redraws fall on whole steps before the end (2:55, 2:50, ...), so the
    timer shows round numbers.
    """
    left = (countdown_ends_at - now).total_seconds()
    steps_left = math.ceil(left / COUNTDOWN_STEP) - 1
    if steps_left <= 0:
        return None
    return countdown_ends_at - timedelta(seconds=steps_left * COUNTDOWN_STEP)


async def send_panel(
    channel: discord.abc.Messageable,
    embed: discord.Embed,
    *,
    content: str | None,
    mention_ids: tuple[int, ...],
    buttons: "CardButtons",
) -> discord.Message:
    """Post the card, with a line of text above it that mentions only the members in mention_ids."""
    mentions = (
        discord.AllowedMentions(users=[discord.Object(member_id) for member_id in mention_ids])
        if mention_ids
        else discord.AllowedMentions.none()
    )
    panel_view = SessionPanelView(buttons)
    message = await channel.send(content=content, embed=embed, view=panel_view, allowed_mentions=mentions)
    # The SessionPanelView registered in setup_hook handles clicks on every
    # card, including cards posted before a restart. Stop this copy so
    # discord.py does not keep a view in memory for every card ever posted.
    panel_view.stop()
    return message


# --- The buttons --------------------------------------------------------------


@dataclass(frozen=True)
class CardButtons:
    """What decides which buttons a card has."""

    started: bool = False
    queue_open: bool = True
    paused: bool = False

    @classmethod
    def of(cls, view: SessionView) -> "CardButtons":
        return cls(started=view.started, queue_open=view.queue_open, paused=view.paused_at is not None)


class SessionPanelView(discord.ui.View):
    """The card's buttons.

    The first row is for the queue and the turns: Join queue, Leave queue,
    Next reader once the session has started, and Close queue, or Reopen
    queue with Join queue greyed out once it is closed. The second is the
    moderator's: Start session, then Pause or Resume; Add time, Transfer
    moderator and End session.

    Without buttons, the view has every button, in as many rows as they need:
    the copy registered in setup_hook needs them all, to handle clicks on any
    card.
    """

    def __init__(self, buttons: CardButtons | None = None) -> None:
        super().__init__(timeout=None)
        if buttons is None:
            return
        if not buttons.started:
            session_button = self.start
        else:
            session_button = self.resume if buttons.paused else self.pause
        rows = [
            [
                self.join,
                self.leave,
                *([self.next_reader] if buttons.started else []),
                self.close_queue if buttons.queue_open else self.reopen_queue,
            ],
            [session_button, self.extend, self.transfer, self.end],
        ]
        self.clear_items()
        for row, items in enumerate(rows):
            for item in items:
                item.row = row
                self.add_item(item)
        self.join.disabled = not buttons.queue_open

    # Discord shows each button's emoji before its label.
    @discord.ui.button(
        label="Join queue",
        emoji="\N{RAISED HAND}",
        style=discord.ButtonStyle.success,
        custom_id="reading:join",
    )
    async def join(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        client = client_of(interaction)
        request = _reader_request(interaction)
        try:
            position = await client.use_cases.join_queue.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        client.wake_session(request.channel_id)
        await reply(
            interaction,
            f"You're number {position} in the queue. I'll mention you here "
            f"{_seconds(HEADS_UP_TIME)} seconds before your turn starts.",
        )

    @discord.ui.button(
        label="Leave queue", emoji="\N{DOOR}", custom_id="reading:leave",
    )
    async def leave(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        client = client_of(interaction)
        request = _reader_request(interaction)
        try:
            await client.use_cases.leave_queue.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        client.wake_session(request.channel_id)
        await reply(interaction, "You've left the queue.")

    @discord.ui.button(
        label="Next reader",
        emoji="\N{BLACK RIGHT-POINTING DOUBLE TRIANGLE WITH VERTICAL BAR}",
        custom_id="reading:next",
    )
    async def next_reader(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        """The reader finishes their turn early, or the moderator skips a reader who isn't there."""
        # Acknowledge the click without a visible reply: the card shows what
        # happened, so the bot only replies if it refuses.
        await interaction.response.defer()
        client = client_of(interaction)
        request = _reader_request(interaction)
        try:
            reader_id = await client.use_cases.end_turn.execute(request)
        except DomainError as error:
            await refuse(interaction, error)
            return
        client.announce(request.channel_id, turn_ended_notice(reader_id, request.actor_id))

    @discord.ui.button(
        label="Close queue", emoji="\N{LOCK}", custom_id="reading:close",
    )
    async def close_queue(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await set_queue_open(interaction, queue_open=False)

    @discord.ui.button(
        label="Reopen queue", emoji="\N{OPEN LOCK}", custom_id="reading:reopen",
    )
    async def reopen_queue(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await set_queue_open(interaction, queue_open=True)

    @discord.ui.button(
        label="Start session",
        emoji="\N{BLACK RIGHT-POINTING TRIANGLE}",
        style=discord.ButtonStyle.primary,
        custom_id="reading:start",
    )
    async def start(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await start_session(interaction)

    @discord.ui.button(
        label="Pause", emoji="\N{DOUBLE VERTICAL BAR}", custom_id="reading:pause"
    )
    async def pause(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await set_paused(interaction, paused=True)

    @discord.ui.button(
        label="Resume",
        emoji="\N{BLACK RIGHT-POINTING TRIANGLE}",
        style=discord.ButtonStyle.primary,
        custom_id="reading:resume",
    )
    async def resume(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await set_paused(interaction, paused=False)

    @discord.ui.button(
        label="Add time", emoji="\N{STOPWATCH}", custom_id="reading:extend",
    )
    async def extend(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await open_extend_popup(interaction)

    @discord.ui.button(
        label="Transfer moderator", emoji="\N{CROWN}", custom_id="reading:transfer",
    )
    async def transfer(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await open_moderator_picker(interaction)

    @discord.ui.button(
        label="End session",
        emoji="\N{OCTAGONAL SIGN}",
        style=discord.ButtonStyle.danger,
        custom_id="reading:end",
    )
    async def end(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await end_session(interaction)

    async def on_error(
        self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item[Any], /
    ) -> None:
        await report_failure(interaction, error)


def _reader_request(interaction: discord.Interaction) -> ReaderRequest:
    return ReaderRequest(channel_id=cast(int, interaction.channel_id), actor_id=interaction.user.id)
