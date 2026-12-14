# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project status

A Discord bot, written in Python, that runs timed reading practice sessions with a queue of readers. It follows the architecture of the sibling project `discord-create-new-channel-bot`. All twelve features in `docs/Features.md` are built and tested, but the bot has not yet been run against a live Discord server. Read the specification in `docs/` before you design anything:

- `docs/Features.md`: the behaviour the bot must have, the decisions taken without the user, and the open questions.
- `docs/Architecture.md`: the hexagonal design you must follow, including how timers work.
- `docs/Technology.md`: the stack (Python, discord.py, aiosqlite, SQLite, python-dotenv, pytest).
- `docs/Documents.md`: the user docs required: `README.md`, `docs/Configure.md`, `docs/Install.md`, `docs/Deploy.md` (systemd on Ubuntu 20.04.6). Keep them in step when behaviour, settings or permissions change. The invite link in Configure.md encodes the permissions as the integer 274877926400 (View Channels, Send Messages, Send Messages in Threads, Embed Links).

## Commands

The project is managed with **uv**. Python 3.14 is pinned in `.python-version`.

```sh
uv sync                                  # create .venv and install dependencies
uv run main.py                           # run the bot (needs a .env file; see .env.example)
uv run pytest                            # run all tests
uv run pytest tests/test_timeline.py     # run one test file
uv run pytest -k "heads_up"              # run tests whose names match
```

No linter or formatter is configured.

## Code layout

```
bot/core/domain/                 reading_session.py (ReadingSession entity, timeline rules, durations, constants), errors.py
bot/core/ports/driving/commands/ reading_session.py (open, join, leave, end turn), moderator_controls.py (start, pause/resume, close/reopen queue, transfer, extend, end),
                                 housekeeping.py (advance, abort, end interrupted sessions)
bot/core/ports/driving/queries/  reading_session.py: GetSession (SessionView), GetModeratedSession
bot/core/ports/driven/           ActiveSessions, SessionHistory, MemberDirectory, VoicePresence, Clock
bot/core/use_cases/              one folder per command or query; session_access.py (require_session, require_moderator)
bot/adapters/driving/discord/    client.py (events, /readingpractice registration), session_runner.py (one task per session),
                                 use_cases.py (UseCases container)
bot/adapters/driving/discord/ui/ open_session.py, session_panel.py (the card), notices.py (text above the card), moderator_controls.py,
                                 messages.py (explain() for every DomainError)
bot/adapters/driven/             discord/member_directory.py + voice_presence.py, sqlite/session_history.py + dbscript.sql,
                                 memory/active_sessions.py, system/clock.py
main.py                          composition root: reads .env, build_use_cases(), starts the client
tests/                           fakes.py + conftest.py (fake driven ports, a `use_cases` fixture; everyone is in VOICE_ID); one file per feature group;
                                 test_session_runner.py drives the runner step by step with a fake channel
```

A new use case needs a driving port, an implementation folder, a field in `UseCases`, wiring in `main.build_use_cases` and in `tests/conftest.py`, and its `DomainError` types in `domain/errors.py` with a message in `ui/messages.explain`.

## Architecture rules that are easy to break

- **The core stays pure**: `bot/core/` imports no `discord`, `sqlite3`, `aiosqlite` or adapter. Driving adapters import ports, request types and read models, never use case classes or driven adapters. `tests/test_architecture.py` enforces both.
- **Time logic lives in the core.** `ReadingSession.advance(now)` and `next_due(now)` decide everything: cancelling a session not started within `START_TIME_LIMIT`, heads-up, turn start and end, the 10-second buffer, the `EMPTY_QUEUE_WAIT` (5 minutes) for readers when a turn is due and the queue is empty (`waiting_until`; a joiner reads `HEADS_UP_TIME` later; a closed queue ends at once), ending. A session is opened (`OpenSession`, waiting, `started_at` None) and then started by its moderator (`StartSession`, refused with an empty queue); the countdown runs from `started_at`, and the first turn is `HEADS_UP_TIME` later. The entity never reads the clock; use cases ask the `Clock` port. The Discord side only sleeps until `next_due` (plus `DUE_SLACK`) or the next 5-second timer redraw.
- **Pausing freezes the timeline.** While `paused_at` is set, `advance` does nothing and every stored time (`ends_at`, `next_turn_at`, `waiting_until`, the current `Turn`) is as if the session resumed at `paused_at`; `_resume` shifts them all by the pause's length (`paused_for` moves `ends_at`). Code that sets a time during a pause must use `paused_at`, not `now` (see `end_turn`). A pause ends by itself after `MAX_PAUSE_TIME` (`PauseTimedOut`), so no new end reason (and no schema change) was needed.
- **Voice channel rules live in the core.** A session has a fixed `voice_channel_id` (the channel itself if opened in a voice channel's chat, else the moderator's at opening; `ModeratorNotInVoice` otherwise). `join` refuses members not in it; `advance(now, in_voice)` skips absent readers when a turn is due (`ReaderSkipped`); `end_turn` (Next reader) is for the reader or the moderator. Use cases get presence from the `VoicePresence` port and reload the session after the lookup.
- **The runner is the only writer of the card.** Buttons change the session through a command, then call `client.wake_session(channel_id)` (or `client.announce(channel_id, notice)` for a notice that must mention someone). `EndSession` only marks the session ended (and records it); the runner's next `AdvanceSession` reports `ended`, removes the session, and the runner shows the summary.
- **Moderator checks live in the use cases** (`require_moderator`), because everyone can click every button.
- **Use cases load, mutate and save.** The fake `ActiveSessions` keeps deep copies, so a use case that forgets `save` fails its tests. Do any slow await (such as a member lookup) before loading the session, or load it again after (see `TransferModerator`), so a session that ended meanwhile is not saved back.
- **Running sessions live in memory only**, with the timers. The database (`reading_sessions`) is a record. `EndInterruptedSessions` (on every `on_ready`) records the end of rows whose session isn't running; it must leave running sessions alone, because Discord reconnects without restarting.
- **The card stays the last message in the channel.** `on_message` passes other members' message IDs to the runner, which posts the card again (send, then delete the old one) when a later ID exists, at most every `REPOST_INTERVAL`. What the bot tells members (`ui/notices.py`) is the card's content, never a separate message; a notice with mentions forces a new post, because edits notify nobody.
- **No session without a card**: if the card can't be posted at the start, the modal handler aborts the session; if a later post fails with Forbidden/NotFound, the runner aborts it.

## discord.py details that matter here

- The card (`SessionPanelView`, custom IDs `reading:<action>`) is a persistent view registered in `setup_hook` with every button; its buttons act on `interaction.channel_id`. `send_panel` stops the copy it sends.
- Interaction tokens expire after 15 minutes, so the card is a normal channel message (`channel.send`), never an interaction response; that is why the modal replies ephemerally and posts the card separately.
- The client uses the `guilds`, `guild_messages` and `voice_states` intents (no privileged intent: it never reads message content) and `max_messages=None`. `DiscordVoicePresence` reads `channel.voice_states`, which the voice_states intent keeps current.
- `SessionPanelView()` (every button, rows left to discord.py) is the copy registered in `setup_hook`. Cards are posted with `SessionPanelView(CardButtons.of(view))`, which keeps the buttons for the session's state (Start session, or Pause/Resume and Next reader; Close queue, or Reopen queue with Join queue disabled) and sets their rows itself: the decorators set no `row`, because a Discord row holds 5 buttons and the registered view has 11. The runner posts the card again whenever `CardButtons.of(view)` changes.
- `DiscordMemberDirectory` falls back to `guild.fetch_member`, because members are not cached without the members intent.
- `setup_hook` syncs the command tree globally on every start.
- Put `TextInput`s in a modal inside `discord.ui.Label`; a `TextInput`'s own `label` is deprecated since discord.py 2.6.
- mypy reports `override` on the modals' `on_error` and `method-assign` on `select.callback`: both are the documented discord.py patterns, as in the sibling project.

## Database schema

`bot/adapters/driven/sqlite/dbscript.sql`, run on every start (`IF NOT EXISTS` throughout, SQL that Postgres also accepts). One table, `reading_sessions`: one row per session, kept after it ends; `ended_at` and `end_reason` are NULL while it runs. Only started sessions get a row (the CHECK on `end_reason` doesn't allow `not_started`, which is never written). `total_seconds` is the session's time when it started, with time added before the start; later extensions are not added.

## Configuration and deployment

- `.env` (ignored by git): `DISCORD_TOKEN`, optionally `DATABASE_PATH` (default `bot.db`).
- The deployment target is Ubuntu 20.04.6 LTS, whose Python is 3.8: provision Python through `uv python install`, not apt.
