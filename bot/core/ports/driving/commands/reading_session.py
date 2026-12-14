"""Command ports for opening a session (features 1 to 3) and for its readers (features 6 and 7, and ending a turn early)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class OpenSessionRequest:
    session_id: int
    """A unique ID for the session, such as the ID of the interaction that opened it."""
    guild_id: int
    channel_id: int
    """The channel the session runs in. A channel has one session at a time."""
    channel_is_voice: bool
    """Whether that channel is a voice channel (its text chat). The session is then for its members."""
    actor_id: int
    """The member opening the session, who becomes its moderator."""
    session_time: str
    """The session's total time, as typed: minutes ("30") or minutes and seconds ("1:30")."""
    turn_time: str
    """How long each reader may read, typed the same way."""


@dataclass(frozen=True)
class ReaderRequest:
    channel_id: int
    actor_id: int


class OpenSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: OpenSessionRequest) -> None:
        """Open a session in the channel, with the actor as its moderator and nobody in its queue.

        The session is for the members of one voice channel: the channel
        itself if it is a voice channel, otherwise the one the moderator is in.
        Members can then join the queue; the session's time counts down once the
        moderator starts it (StartSession). A session not started within
        START_TIME_LIMIT is cancelled. Raises InvalidSessionTime,
        InvalidTurnTime or TurnLongerThanSession, ModeratorNotInVoice, and
        SessionAlreadyRunning if the channel has a session already.
        """


class JoinQueueUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReaderRequest) -> int:
        """Put the actor at the back of the queue, and return their place in it (1 is next).

        Only members in the session's voice channel can join, before or after
        the session starts, while the moderator has not closed the queue. The
        member reading now may join again, for another turn. Raises
        NoSessionHere, AlreadyInQueue with the member's place, QueueClosed, or
        NotInVoiceChannel.
        """


class LeaveQueueUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReaderRequest) -> None:
        """Take the actor out of the queue. Raises NoSessionHere or NotInQueue."""


class EndTurnUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ReaderRequest) -> int:
        """End the turn being read now, and return its reader. The next turn starts TURN_BUFFER later.

        The reader can finish their turn early, and the moderator can skip a
        reader who isn't there. Raises NoSessionHere, NoTurnToEnd if nobody is
        reading, or NotTheReader if the actor is neither the reader nor the
        moderator.
        """
