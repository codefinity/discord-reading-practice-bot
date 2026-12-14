"""Query ports for what the session's card and the moderator's popups show."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class ReadingNow:
    """The turn being read."""

    reader_id: int
    started_at: datetime
    ends_at: datetime


@dataclass(frozen=True)
class SessionView:
    """Everything the session's card shows."""

    channel_id: int
    moderator_id: int
    voice_channel_id: int
    """The voice channel the readers read in."""
    turn_time: timedelta
    session_time: timedelta
    """The session's total time, extensions included."""
    start_by: datetime
    """When the session is cancelled if its moderator has not started it."""
    started_at: datetime | None
    """None until the moderator starts the session."""
    ends_at: datetime | None
    """When the session's time is up; None until it starts."""
    reading: ReadingNow | None
    """None before the first turn and between two turns."""
    next_turn_at: datetime | None
    """None until the session starts."""
    queue: tuple[int, ...]
    """The members waiting to read, first in line first."""
    queue_open: bool
    """False once the moderator has closed the queue."""
    waiting_until: datetime | None
    """While a turn is due and nobody is in the queue: when the session ends if nobody joins."""
    paused_at: datetime | None
    """When the moderator paused the session; None while it runs.

    While it is paused, ends_at, next_turn_at, waiting_until and the reading
    turn's times are as they would be if it resumed at paused_at.
    """
    resumes_by: datetime | None
    """When a paused session resumes by itself."""
    turns_taken: int

    @property
    def started(self) -> bool:
        return self.started_at is not None


@dataclass(frozen=True)
class GetModeratedSessionRequest:
    channel_id: int
    actor_id: int


@dataclass(frozen=True)
class ModeratedSession:
    """What the moderator's popups need."""

    channel_id: int
    max_extension: timedelta
    """The most time that can still be added."""


class GetSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, channel_id: int) -> SessionView | None:
        """Return the channel's session, or None if it has none or its session has ended."""


class GetModeratedSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: GetModeratedSessionRequest) -> ModeratedSession:
        """Return the channel's session if the actor moderates it.

        Raises NoSessionHere or NotTheModerator, so the UI can refuse a member
        before asking them for input. The commands check again when they run.
        """
