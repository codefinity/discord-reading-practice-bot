"""Feature 7: a member leaves the queue."""

from bot.core.ports.driven.active_sessions import ActiveSessions
from bot.core.ports.driving.commands.reading_session import LeaveQueueUseCase, ReaderRequest
from bot.core.use_cases.session_access import require_session


class LeaveQueue(LeaveQueueUseCase):
    def __init__(self, *, sessions: ActiveSessions) -> None:
        self._sessions = sessions

    async def execute(self, request: ReaderRequest) -> None:
        session = await require_session(self._sessions, request.channel_id)
        session.leave(request.actor_id)
        await self._sessions.save(session)
