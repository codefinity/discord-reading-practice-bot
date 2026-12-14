"""Port for the reading sessions running now, with their queues and turns.

The timers that move a session along live in the Discord client, so a restart
stops every session anyway. Implementations may therefore keep sessions in
memory only (see docs/Architecture.md). The session history records that they
ran.
"""

from abc import ABC, abstractmethod

from bot.core.domain.reading_session import ReadingSession


class ActiveSessions(ABC):
    @abstractmethod
    async def add(self, session: ReadingSession) -> None:
        """Remember a new session.

        Raises SessionAlreadyRunning if its channel has a session already, even
        one that has ended but not been removed yet: a channel has one at a time.
        """

    @abstractmethod
    async def get(self, channel_id: int) -> ReadingSession | None:
        """Return the channel's session, or None.

        A session that has ended is returned until it is removed.
        """

    @abstractmethod
    async def save(self, session: ReadingSession) -> None:
        """Store the changes made to a session. Does nothing if it has been removed meanwhile."""

    @abstractmethod
    async def remove(self, channel_id: int) -> None:
        """Forget the channel's session. Does nothing if it has none."""
