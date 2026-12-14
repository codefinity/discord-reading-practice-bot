"""The reader finishes their turn early, or the moderator skips a reader who isn't there."""

from bot.core.ports.driven.active_sessions import ActiveSessions
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driving.commands.reading_session import EndTurnUseCase, ReaderRequest
from bot.core.use_cases.session_access import require_session


class EndTurn(EndTurnUseCase):
    def __init__(self, *, sessions: ActiveSessions, clock: Clock) -> None:
        self._sessions = sessions
        self._clock = clock

    async def execute(self, request: ReaderRequest) -> int:
        now = await self._clock.now()
        session = await require_session(self._sessions, request.channel_id)
        reader_id = session.end_turn(request.actor_id, now)  # raises NoTurnToEnd or NotTheReader
        await self._sessions.save(session)
        return reader_id
