"""Command ports for the work the bot does by itself, on a timer or in response to Discord events.

Moving a session along its timeline (features 8, 9, 11 and 12), ending a
session the bot can no longer run, and keeping the history in step after a
restart.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from bot.core.domain.reading_session import SessionEnded, SessionEvent


@dataclass(frozen=True)
class SessionProgress:
    """What AdvanceSession did, and when to call it again."""

    events: tuple[SessionEvent, ...]
    """What members must be told, in order: ReaderWarned, ReaderSkipped, TurnStarted, WaitingForReaders and PauseTimedOut."""
    ended: SessionEnded | None
    """How the session ended, once it has. It is then gone, and next_due is None."""
    next_due: datetime | None
    """When to call AdvanceSession again, unless something changes first. None once there is no session."""


class AdvanceSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> SessionProgress:
        """Bring the channel's session up to now: end and start turns, warn the next reader, or end it.

        Readers who are not in the session's voice channel when their turn is
        due are skipped.

        Call it at next_due, and as soon as a command has changed the session.
        Once the session has ended, for any reason, this removes it, records
        its end, and reports how it ended. With no session in the channel, it
        reports nothing and next_due is None.
        """


class AbortSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> None:
        """End the channel's session at once, because the bot cannot run it, and record its end.

        For example, the channel was deleted, or the bot cannot post in it.
        Does nothing if the channel has no session.
        """


class EndInterruptedSessionsUseCase(ABC):
    @abstractmethod
    async def execute(self) -> None:
        """Record the end of every session in the history that is not running any more.

        Call it whenever the bot connects. A restart stops every session, and
        their ends would otherwise never be recorded.
        """
