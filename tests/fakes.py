"""Fake driven ports, for testing use cases without Discord, a database or waiting."""

import asyncio
import copy
from datetime import UTC, datetime, timedelta

from bot.core.domain.errors import SessionAlreadyRunning
from bot.core.domain.reading_session import EndReason, ReadingSession
from bot.core.ports.driven.active_sessions import ActiveSessions
from bot.core.ports.driven.clock import Clock
from bot.core.ports.driven.member_directory import MemberDirectory, ServerMember
from bot.core.ports.driven.session_history import SessionHistory, UnfinishedSession
from bot.core.ports.driven.voice_presence import VoicePresence
from bot.core.ports.driving.commands.moderator_controls import ModeratorRequest
from bot.core.ports.driving.commands.reading_session import OpenSessionRequest, ReaderRequest

T0 = datetime(2026, 12, 14, 18, 0, tzinfo=UTC)  # when the sessions in the tests are opened
STARTED = 40  # when the tests' moderator starts them, in seconds after T0: the first turn is at 60
GUILD_ID = 1
CHANNEL_ID = 10
OTHER_CHANNEL_ID = 11
VOICE_ID = 30  # the voice channel the moderator and readers are in
OTHER_VOICE_ID = 31
SESSION_ID = 5000
MODERATOR_ID = 100
READER_A = 201
READER_B = 202
READER_C = 203
BOT_ID = 900
STRANGER_ID = 999  # not in the server


def at(seconds: float) -> datetime:
    """The time this many seconds after T0."""
    return T0 + timedelta(seconds=seconds)


class FakeClock(Clock):
    def __init__(self) -> None:
        self.time = T0

    async def now(self):
        return self.time

    def set(self, seconds: float) -> None:
        """Move the clock to this many seconds after T0."""
        self.time = at(seconds)


class FakeActiveSessions(ActiveSessions):
    """Keeps copies, as a database would, so a use case that forgets to save loses its changes."""

    def __init__(self) -> None:
        self.sessions: dict[int, ReadingSession] = {}

    async def add(self, session):
        if session.channel_id in self.sessions:
            raise SessionAlreadyRunning
        self.sessions[session.channel_id] = copy.deepcopy(session)

    async def get(self, channel_id):
        session = self.sessions.get(channel_id)
        return copy.deepcopy(session) if session is not None else None

    async def save(self, session):
        stored = self.sessions.get(session.channel_id)
        if stored is not None and stored.session_id == session.session_id:
            self.sessions[session.channel_id] = copy.deepcopy(session)

    async def remove(self, channel_id):
        self.sessions.pop(channel_id, None)


class FakeHistory(SessionHistory):
    def __init__(self) -> None:
        self.started: dict[int, ReadingSession] = {}  # session ID -> the session as it started
        self.ended: dict[int, EndReason] = {}
        self.start_error: Exception | None = None

    async def record_start(self, session):
        if self.start_error is not None:
            raise self.start_error
        self.started[session.session_id] = copy.deepcopy(session)

    async def record_end(self, session_id, reason):
        if session_id in self.started and session_id not in self.ended:
            self.ended[session_id] = reason

    async def list_unfinished(self):
        return [
            UnfinishedSession(session_id=session_id, channel_id=session.channel_id)
            for session_id, session in self.started.items()
            if session_id not in self.ended
        ]


class FakeMembers(MemberDirectory):
    def __init__(self) -> None:
        self.members = {
            member_id: ServerMember(member_id=member_id, is_bot=False)
            for member_id in (MODERATOR_ID, READER_A, READER_B, READER_C)
        }
        self.members[BOT_ID] = ServerMember(member_id=BOT_ID, is_bot=True)
        self.lookups: list[int] = []
        self.during_lookup = lambda: None  # lets a test act while a member is looked up

    async def get_member(self, *, guild_id, member_id):
        self.lookups.append(member_id)
        self.during_lookup()
        return self.members.get(member_id)


class FakeVoice(VoicePresence):
    """Everyone in the tests is in VOICE_ID unless a test moves them."""

    def __init__(self) -> None:
        self.channels: dict[int, int] = {
            member_id: VOICE_ID for member_id in (MODERATOR_ID, READER_A, READER_B, READER_C)
        }

    def leave(self, member_id: int) -> None:
        self.channels.pop(member_id, None)

    async def voice_channel_of(self, *, guild_id, member_id):
        return self.channels.get(member_id)

    async def members_in(self, *, guild_id, voice_channel_id):
        return frozenset(member for member, channel in self.channels.items() if channel == voice_channel_id)


def open_session(
    use_cases,
    *,
    session_time: str = "30",
    turn_time: str = "3",
    actor_id: int = MODERATOR_ID,
    channel_id: int = CHANNEL_ID,
    channel_is_voice: bool = False,
    session_id: int = SESSION_ID,
) -> None:
    """Open a session through the OpenSession use case, at the clock's time."""
    request = OpenSessionRequest(
        session_id=session_id,
        guild_id=GUILD_ID,
        channel_id=channel_id,
        channel_is_voice=channel_is_voice,
        actor_id=actor_id,
        session_time=session_time,
        turn_time=turn_time,
    )
    asyncio.run(use_cases.open_session.execute(request))


def begin(
    use_cases,
    clock: "FakeClock",
    seconds: float = STARTED,
    *,
    actor_id: int = MODERATOR_ID,
    channel_id: int = CHANNEL_ID,
) -> None:
    """Have the moderator click Start session, this many seconds after T0."""
    clock.set(seconds)
    asyncio.run(use_cases.start_session.execute(ModeratorRequest(channel_id, actor_id)))


def start(
    use_cases,
    clock: "FakeClock",
    *,
    readers: tuple[int, ...] = (READER_A,),
    session_time: str = "30",
    turn_time: str = "3",
    moderator_id: int = MODERATOR_ID,
    channel_id: int = CHANNEL_ID,
    session_id: int = SESSION_ID,
) -> None:
    """Open a session at T0, have the readers join, and start it at STARTED (40)."""
    clock.set(0)
    open_session(
        use_cases,
        session_time=session_time,
        turn_time=turn_time,
        actor_id=moderator_id,
        channel_id=channel_id,
        session_id=session_id,
    )
    for reader_id in readers:
        join(use_cases, reader_id, channel_id)
    begin(use_cases, clock, actor_id=moderator_id, channel_id=channel_id)


def join(use_cases, member_id: int, channel_id: int = CHANNEL_ID) -> int:
    return asyncio.run(use_cases.join_queue.execute(ReaderRequest(channel_id, member_id)))


def advance(use_cases, clock: FakeClock, seconds: float, channel_id: int = CHANNEL_ID):
    """Run AdvanceSession at this many seconds after T0."""
    clock.set(seconds)
    return asyncio.run(use_cases.advance_session.execute(channel_id))


def new_session(
    *,
    session_minutes: float = 30,
    turn_minutes: float = 3,
    now=T0,
    session_id: int = SESSION_ID,
    channel_id: int = CHANNEL_ID,
) -> ReadingSession:
    """A session just opened, not started, with nobody in the queue."""
    return ReadingSession.open(
        session_id=session_id,
        guild_id=GUILD_ID,
        channel_id=channel_id,
        moderator_id=MODERATOR_ID,
        voice_channel_id=VOICE_ID,
        session_time=timedelta(minutes=session_minutes),
        turn_time=timedelta(minutes=turn_minutes),
        now=now,
    )


def started_session(
    *,
    session_minutes: float = 30,
    turn_minutes: float = 3,
    readers: tuple[int, ...] = (READER_A,),
) -> ReadingSession:
    """A session opened at T0, with the readers in its queue, and started at STARTED (40)."""
    session = new_session(session_minutes=session_minutes, turn_minutes=turn_minutes)
    for reader_id in readers:
        session.join(reader_id, VOICE_ID)
    session.start(at(STARTED))
    return session
