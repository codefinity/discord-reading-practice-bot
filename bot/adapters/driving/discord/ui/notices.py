"""The line of text above the session's card that tells members what just happened, and mentions them.

The card is the bot's only message in the channel, so that it stays the last
one (see session_runner.py). What the bot has to tell members is therefore
the card's text: the heads-up for the next reader (feature 11), the start of a
turn (feature 8), a turn ended early or skipped, an empty queue the session
waits on (feature 12), the queue closed or reopened, the session paused or
resumed, and a new moderator (feature 4). The members it is for are mentioned once, when the card is posted with it;
when the card is posted again to stay at the bottom, the text stays but nobody
is mentioned again.
"""

from dataclasses import dataclass

import discord

from bot.adapters.driving.discord.ui.messages import format_duration
from bot.core.domain.reading_session import ReaderSkipped, ReaderWarned, Turn, WaitingForReaders


@dataclass(frozen=True)
class Notice:
    text: str
    mention_ids: tuple[int, ...]

    def and_then(self, later: "Notice") -> "Notice":
        """Both notices, for two things that happened at once."""
        return Notice(text=f"{self.text}\n{later.text}", mention_ids=self.mention_ids + later.mention_ids)


def heads_up_notice(event: ReaderWarned) -> Notice:
    """Feature 11: the next reader's turn is coming."""
    return Notice(
        text=f"\N{ALARM CLOCK} <@{event.reader_id}>, you're reading next! "
        f"Your turn starts {discord.utils.format_dt(event.turn_starts_at, 'R')}.",
        mention_ids=(event.reader_id,),
    )


def turn_started_notice(turn: Turn) -> Notice:
    """Feature 8: a reader's turn has started."""
    return Notice(
        text=f"\N{OPEN BOOK} <@{turn.reader_id}>, it's your turn to read! "
        f"You have **{format_duration(turn.ends_at - turn.started_at)}**.",
        mention_ids=(turn.reader_id,),
    )


def reader_skipped_notice(event: ReaderSkipped) -> Notice:
    """A reader wasn't in the voice channel when their turn was due. Nobody is mentioned."""
    return Notice(
        text=f"\N{BLACK RIGHT-POINTING DOUBLE TRIANGLE WITH VERTICAL BAR} <@{event.reader_id}> isn't in "
        "the voice channel, so their turn was skipped.",
        mention_ids=(),
    )


def turn_ended_notice(reader_id: int, actor_id: int) -> Notice:
    """The reader finished their turn early, or the moderator skipped it. Nobody is mentioned."""
    if actor_id == reader_id:
        text = f"\N{WHITE HEAVY CHECK MARK} <@{reader_id}> finished reading."
    else:
        text = f"\N{BLACK RIGHT-POINTING DOUBLE TRIANGLE WITH VERTICAL BAR} <@{actor_id}> skipped <@{reader_id}>'s turn."
    return Notice(text=text, mention_ids=())


def queue_notice(queue_open: bool) -> Notice:
    """The moderator closed the queue, or reopened it. Nobody is mentioned."""
    if queue_open:
        text = "\N{OPEN LOCK} The moderator reopened the queue: click **Join queue** to read."
    else:
        text = "\N{LOCK} The moderator closed the queue: nobody else can join it."
    return Notice(text=text, mention_ids=())


def waiting_notice(event: WaitingForReaders) -> Notice:
    """Feature 12: nobody is in the queue, and the session waits for someone to join. Nobody is mentioned."""
    return Notice(
        text="\N{HOURGLASS WITH FLOWING SAND} The queue is empty. Click **Join queue** to read: "
        f"the session ends {discord.utils.format_dt(event.ends_at, 'R')} if nobody joins.",
        mention_ids=(),
    )


def paused_notice() -> Notice:
    """The moderator paused the session. Nobody is mentioned."""
    return Notice(
        text="\N{DOUBLE VERTICAL BAR} The moderator paused the session: the timers have stopped.",
        mention_ids=(),
    )


def resumed_notice(reader_id: int | None, *, timed_out: bool) -> Notice:
    """The session resumed: the moderator resumed it, or its pause timed out. The reader is mentioned."""
    if timed_out:
        text = "\N{BLACK RIGHT-POINTING TRIANGLE} The pause has lasted its longest, so the session has resumed."
    else:
        text = "\N{BLACK RIGHT-POINTING TRIANGLE} The moderator resumed the session."
    if reader_id is None:
        return Notice(text=text, mention_ids=())
    return Notice(text=f"{text} <@{reader_id}>, carry on reading!", mention_ids=(reader_id,))


def new_moderator_notice(moderator_id: int, previous_id: int) -> Notice:
    """Feature 4: someone else moderates the session now. Only the new moderator is mentioned."""
    return Notice(
        text=f"\N{CROWN} <@{moderator_id}> is now the moderator of this reading session, "
        f"taking over from <@{previous_id}>.",
        mention_ids=(moderator_id,),
    )
