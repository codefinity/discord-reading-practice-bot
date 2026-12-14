"""What the session's card shows."""

from bot.core.ports.driven.active_sessions import ActiveSessions
from bot.core.ports.driving.queries.reading_session import GetSessionUseCase, ReadingNow, SessionView


class GetSession(GetSessionUseCase):
    def __init__(self, *, sessions: ActiveSessions) -> None:
        self._sessions = sessions

    async def execute(self, channel_id: int) -> SessionView | None:
        session = await self._sessions.get(channel_id)
        if session is None or session.ended is not None:
            return None
        current = session.current
        return SessionView(
            channel_id=session.channel_id,
            moderator_id=session.moderator_id,
            voice_channel_id=session.voice_channel_id,
            turn_time=session.turn_time,
            session_time=session.session_time,
            start_by=session.start_by,
            started_at=session.started_at,
            ends_at=session.ends_at,
            reading=(
                ReadingNow(
                    reader_id=current.reader_id, started_at=current.started_at, ends_at=current.ends_at
                )
                if current is not None
                else None
            ),
            next_turn_at=session.next_turn_at,
            queue=tuple(session.queue),
            queue_open=session.queue_open,
            waiting_until=session.waiting_until,
            paused_at=session.paused_at,
            resumes_by=session.resumes_by,
            turns_taken=session.turns_taken,
        )
