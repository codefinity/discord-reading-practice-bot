"""The reading session: its moderator, the queue of readers, and the timeline of their turns.

A session is opened in one channel, for the members of one voice channel, and
waits there while they join its queue. The moderator can close the queue, so
that nobody else joins, and reopen it. When the moderator starts it, its total
time starts counting down, and the members in the queue read one at a time,
each for the session's time per reader, with TURN_BUFFER between two turns.
The next reader is told HEADS_UP_TIME before their turn starts; a reader who
is not in the voice channel when their turn is due is skipped. The reader can
finish their turn early, and the moderator can end it. The moderator can
pause the session, which stops its countdown and the reader's, and resume it;
a pause ends by itself after MAX_PAUSE_TIME. When a turn is due and nobody is
in the queue, the session waits EMPTY_QUEUE_WAIT for someone to join. The
session ends when its total time is up, when that wait is over with nobody
in the queue, or when its moderator ends it. A session that is never started is cancelled after
START_TIME_LIMIT.

Nothing here reads the clock: whatever depends on time takes `now`, so the
rules can be tested without waiting.
"""

from collections.abc import Container
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from enum import Enum

from bot.core.domain.errors import (
    AlreadyInQueue,
    AlreadyModerator,
    AlreadyStarted,
    InvalidExtension,
    InvalidSessionTime,
    InvalidTurnTime,
    NoTurnToEnd,
    NotInQueue,
    NotInVoiceChannel,
    NotStartedYet,
    NotTheReader,
    QueueClosed,
    QueueIsEmpty,
    TurnLongerThanSession,
)

# Feature 9: the pause between the end of one turn and the start of the next.
TURN_BUFFER = timedelta(seconds=10)

# Feature 11: how long before their turn the next reader is told it is coming.
# The first turn starts this long after the moderator starts the session, so
# the first reader is told as early as everyone else.
HEADS_UP_TIME = timedelta(seconds=20)

# How long an open session waits for its moderator to start it before it is
# cancelled, so a forgotten session doesn't keep its channel forever.
START_TIME_LIMIT = timedelta(minutes=15)

# Feature 12: how long the session waits for someone to join, when a turn is
# due and nobody is in the queue, before it ends.
EMPTY_QUEUE_WAIT = timedelta(minutes=5)

# How long a pause lasts at most. Then the session resumes by itself, so a
# pause the moderator forgot doesn't keep the channel forever.
MAX_PAUSE_TIME = timedelta(minutes=30)

# What the moderator may choose. The longest session counts its extensions.
MIN_SESSION_TIME = timedelta(minutes=2)
MAX_SESSION_TIME = timedelta(hours=4)
MIN_TURN_TIME = timedelta(seconds=30)
MAX_TURN_TIME = timedelta(hours=1)
MIN_EXTENSION = timedelta(minutes=1)

# A turn is never started with less than MIN_TURN_TIME left in the session:
# the session ends instead. A turn with more than that, but less than the time
# per reader, is cut short at the session's end.

# Enough digits for any duration allowed, and few enough for timedelta.
_MAX_MINUTE_DIGITS = 4


# --- Durations, as the moderator types them -----------------------------------


def parse_duration(raw: str) -> timedelta | None:
    """Read minutes ("5") or minutes and seconds ("1:30"). Return None if it is neither."""
    minutes, colon, seconds = raw.strip().partition(":")
    if not (minutes.isascii() and minutes.isdigit() and len(minutes) <= _MAX_MINUTE_DIGITS):
        return None
    if colon and not (len(seconds) == 2 and seconds.isascii() and seconds.isdigit() and int(seconds) < 60):
        return None
    return timedelta(minutes=int(minutes), seconds=int(seconds) if colon else 0)


def clean_session_time(raw: str) -> timedelta:
    """Return the session's total time, or raise InvalidSessionTime."""
    duration = parse_duration(raw)
    if duration is None or not MIN_SESSION_TIME <= duration <= MAX_SESSION_TIME:
        raise InvalidSessionTime
    return duration


def clean_turn_time(raw: str, session_time: timedelta) -> timedelta:
    """Return the time per reader, or raise InvalidTurnTime or TurnLongerThanSession."""
    duration = parse_duration(raw)
    if duration is None or not MIN_TURN_TIME <= duration <= MAX_TURN_TIME:
        raise InvalidTurnTime
    if duration > session_time:
        raise TurnLongerThanSession
    return duration


# --- What happens in a session ------------------------------------------------


class EndReason(Enum):
    """Why a session ended. The values are stored in the session history."""

    TIME_UP = "time_up"
    QUEUE_EMPTY = "queue_empty"  # feature 12
    ENDED_BY_MODERATOR = "ended_by_moderator"  # feature 10
    INTERRUPTED = "interrupted"  # the bot could not run it any more, for example after a restart
    # The moderator did not start it within START_TIME_LIMIT. Never stored:
    # the history only records sessions that started.
    NOT_STARTED = "not_started"


@dataclass(frozen=True)
class Turn:
    """One member's turn to read."""

    reader_id: int
    started_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class ReaderWarned:
    """Feature 11: the next reader's turn starts in HEADS_UP_TIME or less."""

    reader_id: int
    turn_starts_at: datetime


@dataclass(frozen=True)
class TurnStarted:
    """Feature 8: a member's turn to read has started."""

    turn: Turn


@dataclass(frozen=True)
class ReaderSkipped:
    """The first reader in the queue was not in the voice channel when their turn was due."""

    reader_id: int


@dataclass(frozen=True)
class SessionEnded:
    """How a session ended, for its summary."""

    reason: EndReason
    moderator_id: int
    turns_taken: int
    started_at: datetime | None
    """None if the session ended before its moderator started it."""
    ended_at: datetime
    queue_closed: bool = False
    """Whether the moderator had closed the queue."""


@dataclass(frozen=True)
class WaitingForReaders:
    """Feature 12: a turn is due and nobody is in the queue, so the session waits for someone to join."""

    ends_at: datetime
    """When the session ends if nobody has joined."""


@dataclass(frozen=True)
class PauseTimedOut:
    """The session was paused for MAX_PAUSE_TIME, so it resumed by itself."""

    reader_id: int | None
    """The member whose turn carries on, if any."""


# What advance reports for the Discord client to tell members.
SessionEvent = ReaderWarned | TurnStarted | ReaderSkipped | WaitingForReaders | PauseTimedOut


@dataclass(eq=False)
class ReadingSession:
    """A reading session in one channel. Use cases load it, call its methods and save it."""

    session_id: int
    guild_id: int
    channel_id: int
    moderator_id: int
    voice_channel_id: int
    """The voice channel the readers read in. Only its members can join the queue."""
    turn_time: timedelta
    session_time: timedelta
    """The session's total time, extensions included. It counts down from started_at."""
    opened_at: datetime
    started_at: datetime | None = None
    """When the moderator started the session; None until then."""
    next_turn_at: datetime | None = None
    """When the next turn is due: HEADS_UP_TIME after the start, then TURN_BUFFER after each turn."""
    queue: list[int] = field(default_factory=list)
    """The members waiting to read, first in line first."""
    queue_open: bool = True
    """Whether members can join the queue. The moderator can close it, and reopen it."""
    current: Turn | None = None
    warned_reader_id: int | None = None
    """The member told that their turn is coming (feature 11), until their turn starts."""
    turns_taken: int = 0
    waiting_until: datetime | None = None
    """While a turn is due and nobody is in the queue: when the session ends if nobody joins."""
    paused_at: datetime | None = None
    """When the moderator paused the session; None while it runs."""
    paused_for: timedelta = timedelta(0)
    """How long the session's earlier pauses lasted, which moves its end that much later."""
    ended: SessionEnded | None = None

    @classmethod
    def open(
        cls,
        *,
        session_id: int,
        guild_id: int,
        channel_id: int,
        moderator_id: int,
        voice_channel_id: int,
        session_time: timedelta,
        turn_time: timedelta,
        now: datetime,
    ) -> "ReadingSession":
        """A new session, waiting to be started, with the member who opened it as its moderator."""
        return cls(
            session_id=session_id,
            guild_id=guild_id,
            channel_id=channel_id,
            moderator_id=moderator_id,
            voice_channel_id=voice_channel_id,
            turn_time=turn_time,
            session_time=session_time,
            opened_at=now,
        )

    @property
    def started(self) -> bool:
        return self.started_at is not None

    @property
    def ends_at(self) -> datetime | None:
        """When the session's time is up, once it has started.

        While the session is paused, this and every other time it holds are
        as they would be if it resumed at paused_at: resuming moves them all
        later by the length of the pause.
        """
        if self.started_at is None:
            return None
        return self.started_at + self.session_time + self.paused_for

    @property
    def paused(self) -> bool:
        return self.paused_at is not None

    @property
    def resumes_by(self) -> datetime | None:
        """When a paused session resumes by itself."""
        return self.paused_at + MAX_PAUSE_TIME if self.paused_at is not None else None

    @property
    def start_by(self) -> datetime:
        """When the session is cancelled if its moderator has not started it."""
        return self.opened_at + START_TIME_LIMIT

    # --- Features 6 and 7: the queue ------------------------------------------

    def join(self, member_id: int, voice_channel_id: int | None) -> int:
        """Put the member at the back of the queue, and return their place in it (1 is next).

        voice_channel_id is the voice channel the member is in, if any: only
        members in the session's voice channel can join, and only while the
        queue is open. The member reading now may join again, for another turn.
        Raises AlreadyInQueue, QueueClosed or NotInVoiceChannel.
        """
        if member_id in self.queue:
            raise AlreadyInQueue(self.queue.index(member_id) + 1)
        if not self.queue_open:
            raise QueueClosed
        if voice_channel_id != self.voice_channel_id:
            raise NotInVoiceChannel(self.voice_channel_id)
        self.queue.append(member_id)
        return len(self.queue)

    def set_queue_open(self, queue_open: bool) -> bool:
        """Close the queue, so that nobody else can join it, or reopen it. Return whether it changed.

        Members in a closed queue keep their places, and can still leave it.
        """
        changed = queue_open != self.queue_open
        self.queue_open = queue_open
        return changed

    def leave(self, member_id: int) -> None:
        """Take the member out of the queue, or raise NotInQueue."""
        if member_id not in self.queue:
            raise NotInQueue
        self.queue.remove(member_id)
        if member_id == self.warned_reader_id:
            # Whoever is now first in line is told instead (see advance). If
            # this member joins again and comes first, they are told again.
            self.warned_reader_id = None

    # --- The moderator: start (features 2 and 3), hand over (4), extend (5), end (10)

    def start(self, now: datetime) -> None:
        """Start the session's countdown. The first turn starts HEADS_UP_TIME later.

        Raises AlreadyStarted, or QueueIsEmpty: a session needs a reader to
        start.
        """
        if self.started:
            raise AlreadyStarted
        if not self.queue:
            raise QueueIsEmpty
        self.started_at = now
        self.next_turn_at = now + HEADS_UP_TIME

    def set_paused(self, paused: bool, now: datetime) -> bool:
        """Pause the session, or resume it. Return whether it changed.

        A pause stops the session's countdown and the reader's: no turn starts
        or ends, and nobody is told anything. Resuming moves every time later
        by the length of the pause, so the reader keeps the time they had left,
        and the session ends that much later. Raises NotStartedYet if the
        session hasn't started.
        """
        if not paused:
            if self.paused_at is None:
                return False
            self._resume(now)
            return True
        if not self.started:
            raise NotStartedYet
        if self.paused_at is not None:
            return False
        self.paused_at = now
        return True

    def _resume(self, now: datetime) -> None:
        assert self.paused_at is not None and self.next_turn_at is not None
        pause = max(now - self.paused_at, timedelta(0))
        self.paused_for += pause
        self.next_turn_at += pause
        if self.waiting_until is not None:
            self.waiting_until += pause
        if self.current is not None:
            self.current = replace(
                self.current,
                started_at=self.current.started_at + pause,
                ends_at=self.current.ends_at + pause,
            )
        self.paused_at = None

    def hand_over(self, member_id: int) -> None:
        """Make another member the moderator, or raise AlreadyModerator."""
        if member_id == self.moderator_id:
            raise AlreadyModerator
        self.moderator_id = member_id

    @property
    def max_extension(self) -> timedelta:
        """The most time that can still be added before the session reaches MAX_SESSION_TIME."""
        return max(MAX_SESSION_TIME - self.session_time, timedelta(0))

    def extend(self, extra: timedelta) -> None:
        """Make the session longer, or raise InvalidExtension. It may be started or not."""
        if not MIN_EXTENSION <= extra <= self.max_extension:
            raise InvalidExtension(self.max_extension)
        self.session_time += extra
        if self.current is not None:
            # A turn cut short by the session's end gets back the time it lost.
            ends_at = min(self.current.started_at + self.turn_time, self._ends_at())
            self.current = replace(self.current, ends_at=ends_at)
            self.next_turn_at = ends_at + TURN_BUFFER

    def end_turn(self, actor_id: int, now: datetime) -> int:
        """End the turn being read now, and return its reader. The next turn starts TURN_BUFFER later.

        The reader can finish early, and the moderator can skip a reader who
        isn't there. Raises NoTurnToEnd if nobody is reading, and NotTheReader
        if the actor is neither the reader nor the moderator.
        """
        if self.current is None:
            raise NoTurnToEnd
        reader_id = self.current.reader_id
        if actor_id not in (reader_id, self.moderator_id):
            raise NotTheReader
        self.current = None
        # While paused, the turn ends as of the pause: the next one starts
        # TURN_BUFFER after the session resumes.
        self.next_turn_at = (self.paused_at or now) + TURN_BUFFER
        return reader_id

    def end(self, reason: EndReason, now: datetime) -> SessionEnded:
        """End the session, unless it has ended already, and return how it ended."""
        if self.ended is None:
            self.current = None
            self.ended = SessionEnded(
                reason=reason,
                moderator_id=self.moderator_id,
                turns_taken=self.turns_taken,
                started_at=self.started_at,
                ended_at=now,
                queue_closed=not self.queue_open,
            )
        return self.ended

    # --- Features 8, 9, 11 and 12: the timeline -------------------------------

    def advance(self, now: datetime, in_voice: Container[int] | None = None) -> list[SessionEvent]:
        """Bring the session up to `now`, and return what members must be told.

        Call it at next_due, and whenever the session changes. Before the
        session starts, it only cancels it once START_TIME_LIMIT is over. While
        it is paused, it does nothing until MAX_PAUSE_TIME is over, and then
        resumes it. Then it ends the turn that is over, then ends the session
        if there is no time left for another turn, or starts the next turn if
        it is due (feature 9). If a turn is due and nobody is waiting (feature
        12), the session waits EMPTY_QUEUE_WAIT for someone to join, and then
        ends; a member who joins meanwhile reads HEADS_UP_TIME later. With the
        queue closed, nobody can join, so it ends at once. Last, it warns the
        first member in the queue once their turn is HEADS_UP_TIME away or
        less (feature 11).

        in_voice holds the members in the session's voice channel now. When a
        turn is due, the readers first in the queue who are not in it are
        skipped: they leave the queue, and the next reader reads. With None,
        nobody is skipped.
        """
        if self.ended is not None:
            return []
        if self.next_turn_at is None:  # not started
            if now >= self.start_by:
                self.end(EndReason.NOT_STARTED, now)
            return []

        events: list[SessionEvent] = []
        if self.paused_at is not None:
            resumes_at = self.paused_at + MAX_PAUSE_TIME
            if now < resumes_at:
                return []
            self._resume(resumes_at)
            events.append(PauseTimedOut(self.current.reader_id if self.current is not None else None))
        if self.current is not None and now >= self.current.ends_at:
            self.current = None
        if self.current is None:
            if not self._fits_a_turn(max(now, self.next_turn_at)):
                self.end(EndReason.TIME_UP, now)
                return []
            if now >= self.next_turn_at:
                while self.queue and in_voice is not None and self.queue[0] not in in_voice:
                    events.append(ReaderSkipped(self.queue.pop(0)))
                if self.queue and self.waiting_until is not None:
                    # Someone joined while the session waited: they are told
                    # now, and read HEADS_UP_TIME later, like every reader.
                    self.waiting_until = None
                    self.next_turn_at = now + HEADS_UP_TIME
                elif self.queue:
                    events.append(self._start_turn(now))
                elif not self.queue_open:
                    self.end(EndReason.QUEUE_EMPTY, now)  # nobody can join a closed queue
                    return events
                else:
                    if self.waiting_until is None:
                        self.waiting_until = self.next_turn_at + EMPTY_QUEUE_WAIT
                        events.append(WaitingForReaders(ends_at=self.waiting_until))
                    if now >= self.waiting_until:
                        self.end(EndReason.QUEUE_EMPTY, now)
                    return events
        if self._heads_up_due(now, self.next_turn_at):
            self.warned_reader_id = self.queue[0]
            events.append(ReaderWarned(reader_id=self.queue[0], turn_starts_at=self.next_turn_at))
        return events

    def next_due(self, now: datetime) -> datetime | None:
        """When advance must be called next if nothing else changes, or None once the session has ended."""
        if self.ended is not None:
            return None
        if self.next_turn_at is None:  # not started
            return self.start_by
        if self.paused_at is not None:
            return self.paused_at + MAX_PAUSE_TIME
        if self.waiting_until is not None:
            # Someone joining wakes the session up; otherwise, it ends when the
            # wait is over, or sooner if its time runs out for another turn.
            return min(self.waiting_until, self._ends_at() - MIN_TURN_TIME)
        times = [self.next_turn_at - HEADS_UP_TIME, self.next_turn_at]
        if self.current is not None:
            times.append(self.current.ends_at)
        # After advance, next_turn_at is always later than now.
        return min((time for time in times if time > now), default=self.next_turn_at)

    def _start_turn(self, now: datetime) -> TurnStarted:
        reader_id = self.queue.pop(0)
        self.current = Turn(
            reader_id=reader_id,
            started_at=now,
            ends_at=min(now + self.turn_time, self._ends_at()),
        )
        self.next_turn_at = self.current.ends_at + TURN_BUFFER
        self.warned_reader_id = None
        self.turns_taken += 1
        return TurnStarted(self.current)

    def _heads_up_due(self, now: datetime, next_turn_at: datetime) -> bool:
        return (
            bool(self.queue)
            and self.queue[0] != self.warned_reader_id
            and now >= next_turn_at - HEADS_UP_TIME
            and self._fits_a_turn(next_turn_at)
        )

    def _fits_a_turn(self, start: datetime) -> bool:
        return self._ends_at() - start >= MIN_TURN_TIME

    def _ends_at(self) -> datetime:
        ends_at = self.ends_at
        assert ends_at is not None, "only a started session has turns"
        return ends_at
