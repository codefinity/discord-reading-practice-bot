"""Port for the record of the reading sessions that ran: where, who started them, when and how they ended.

Only sessions that started are recorded: a session cancelled before its
moderator started it leaves no record.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from bot.core.domain.reading_session import EndReason, ReadingSession


@dataclass(frozen=True)
class UnfinishedSession:
    """A session whose end has not been recorded."""

    session_id: int
    channel_id: int


class SessionHistory(ABC):
    @abstractmethod
    async def record_start(self, session: ReadingSession) -> None:
        """Record a session that has just started, and that it started now."""

    @abstractmethod
    async def record_end(self, session_id: int, reason: EndReason) -> None:
        """Record that the session ended now, and why.

        Does nothing if its end is recorded already, or if the session is unknown.
        """

    @abstractmethod
    async def list_unfinished(self) -> list[UnfinishedSession]:
        """Return the sessions whose end has not been recorded."""
