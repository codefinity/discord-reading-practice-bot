"""Features 8, 9, 11 and 12: move a session along its timeline."""

from bot.core.ports.driven.active_sessions import ActiveSessions
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.session_history import SessionHistory
from bot.core.ports.driven.voice_presence import VoicePresence
from bot.core.ports.driving.commands.housekeeping import AdvanceSessionUseCase, SessionProgress

_NO_SESSION = SessionProgress(events=(), ended=None, next_due=None)


class AdvanceSession(AdvanceSessionUseCase):
    def __init__(
        self, *, sessions: ActiveSessions, history: SessionHistory, voice: VoicePresence, clock: Clock
    ) -> None:
        self._sessions = sessions
        self._history = history
        self._voice = voice
        self._clock = clock

    async def execute(self, channel_id: int) -> SessionProgress:
        now = await self._clock.now()
        session = await self._sessions.get(channel_id)
        if session is None:
            return _NO_SESSION
        in_voice: frozenset[int] | None = None
        if session.started and session.ended is None:
            # Who can read if a turn is due: readers not in the voice channel are skipped.
            in_voice = await self._voice.members_in(
                guild_id=session.guild_id, voice_channel_id=session.voice_channel_id
            )
            # The session may have changed, or ended, during the lookup.
            session = await self._sessions.get(channel_id)
            if session is None:
                return _NO_SESSION

        events = tuple(session.advance(now, in_voice))
        if session.ended is not None:
            # It ended just now, or the moderator ended it since the last call.
            await self._sessions.remove(channel_id)
            # Does nothing if EndSession has recorded it already.
            await self._history.record_end(session.session_id, session.ended.reason)
            return SessionProgress(events=events, ended=session.ended, next_due=None)

        await self._sessions.save(session)
        return SessionProgress(events=events, ended=None, next_due=session.next_due(now))
