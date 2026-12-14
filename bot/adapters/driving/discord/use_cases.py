"""The use cases the Discord adapter calls, each typed by its driving port.

main.py builds the implementations and hands them to the client. Commands
change something; queries only read.
"""

from dataclasses import dataclass

from bot.core.ports.driving.commands.housekeeping import (
    AbortSessionUseCase,
    AdvanceSessionUseCase,
    EndInterruptedSessionsUseCase,
)
from bot.core.ports.driving.commands.moderator_controls import (
    EndSessionUseCase,
    ExtendSessionUseCase,
    SetPausedUseCase,
    SetQueueOpenUseCase,
    StartSessionUseCase,
    TransferModeratorUseCase,
)
from bot.core.ports.driving.commands.reading_session import (
    EndTurnUseCase,
    JoinQueueUseCase,
    LeaveQueueUseCase,
    OpenSessionUseCase,
)
from bot.core.ports.driving.queries.reading_session import (
    GetModeratedSessionUseCase,
    GetSessionUseCase,
)


@dataclass(frozen=True)
class UseCases:
    # --- Commands ---
    # Features 1 to 3: /readingpractice
    open_session: OpenSessionUseCase
    # Features 6 and 7: the readers' buttons, and Next reader (for the reader or the moderator)
    join_queue: JoinQueueUseCase
    leave_queue: LeaveQueueUseCase
    end_turn: EndTurnUseCase
    # The moderator's buttons: Start session, Pause, Close queue, and features 4, 5 and 10
    start_session: StartSessionUseCase
    set_paused: SetPausedUseCase
    set_queue_open: SetQueueOpenUseCase
    transfer_moderator: TransferModeratorUseCase
    extend_session: ExtendSessionUseCase
    end_session: EndSessionUseCase
    # Features 8, 9, 11 and 12, and other housekeeping
    advance_session: AdvanceSessionUseCase
    abort_session: AbortSessionUseCase
    end_interrupted_sessions: EndInterruptedSessionsUseCase

    # --- Queries ---
    get_session: GetSessionUseCase  # the card
    get_moderated_session: GetModeratedSessionUseCase  # the moderator's popups
