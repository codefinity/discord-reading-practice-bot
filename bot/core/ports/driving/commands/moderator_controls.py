"""Command ports for what the moderator can do with their session: start it, pause it, close its queue, and features 4, 5 and 10.

Every command here checks that the member who acted (the actor) moderates the
session in the channel, and raises NoSessionHere or NotTheModerator if not.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import timedelta


@dataclass(frozen=True)
class ModeratorRequest:
    channel_id: int
    actor_id: int


@dataclass(frozen=True)
class TransferModeratorRequest(ModeratorRequest):
    new_moderator_id: int


@dataclass(frozen=True)
class ExtendSessionRequest(ModeratorRequest):
    extra_time: str
    """The time to add, as typed: minutes ("10") or minutes and seconds ("2:30")."""


class StartSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ModeratorRequest) -> None:
        """Start the session: its total time starts counting down, and the first turn starts HEADS_UP_TIME later.

        Raises AlreadyStarted, or QueueIsEmpty if nobody has joined the queue.
        The start is then recorded in the history. If that fails, the error is
        raised, but the session has started.
        """


@dataclass(frozen=True)
class SetQueueOpenRequest(ModeratorRequest):
    queue_open: bool
    """False to close the queue, True to reopen it."""


class SetQueueOpenUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SetQueueOpenRequest) -> bool:
        """Close the queue, so that nobody else can join it, or reopen it. Return whether it changed.

        Members already in a closed queue keep their places, and can still
        leave it. Works before and after the session starts.
        """


@dataclass(frozen=True)
class SetPausedRequest(ModeratorRequest):
    paused: bool
    """True to pause the session, False to resume it."""


class SetPausedUseCase(ABC):
    @abstractmethod
    async def execute(self, request: SetPausedRequest) -> bool:
        """Pause the session, or resume it. Return whether it changed.

        A pause stops the session's countdown and the reader's; resuming
        carries on from where they stopped, so the session ends later. A pause
        ends by itself after MAX_PAUSE_TIME. Raises NotStartedYet when pausing
        a session that hasn't started.
        """


class TransferModeratorUseCase(ABC):
    @abstractmethod
    async def execute(self, request: TransferModeratorRequest) -> None:
        """Make another member the session's moderator. The actor loses the controls.

        Raises AlreadyModerator if the actor chose themselves, NotAServerMember
        if the member is not in the server, and BotCannotModerate for a bot.
        """


class ExtendSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ExtendSessionRequest) -> timedelta:
        """Make the session longer, started or not, and return its new total time.

        A turn that was cut short by the session's end gets back the time it
        lost. Raises InvalidExtension unless the time is at least MIN_EXTENSION,
        and keeps the session within MAX_SESSION_TIME.
        """


class EndSessionUseCase(ABC):
    @abstractmethod
    async def execute(self, request: ModeratorRequest) -> None:
        """End the session now, started or not, and record its end if it had started.

        The next AdvanceSession reports how it ended and removes it.
        """
