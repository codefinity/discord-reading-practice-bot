# Reading practice bot for Discord

This Discord bot runs timed reading practice sessions for a group in a voice channel. A member opens a session with `/readingpractice` and becomes its moderator. Readers in the voice channel join a queue with a button, the moderator starts the session, and the readers read one at a time, each with a visual timer. The bot mentions the next reader 20 seconds before their turn, leaves 10 seconds between readers, and ends the session when its time is up or nobody has joined the queue for 5 minutes.

## How it works

1. A member types **`/readingpractice`** in a channel: a text channel, a voice channel's text chat or a thread. A popup asks for the **total time** of the session (2 to 240 minutes) and the **time for each reader** (30 seconds to 60 minutes; type `3` for 3 minutes or `1:30` for a minute and a half).
2. The bot posts the session's **card** in the channel. The member who opened it is its **moderator**. The session is for one **voice channel**: the one whose text chat the command was used in, or else the one the moderator is in (they must be in one).
3. Readers in that voice channel click **Join queue**. When they are ready, the moderator clicks **Start session**: the session's total time starts **counting down** on the card, and the first turn starts 20 seconds later. A session not started within 15 minutes is cancelled.
4. **20 seconds** before each turn, the bot mentions the next reader on the card.
5. When a turn starts, the card mentions the reader and shows their **timer**: a bar of squares that shrinks and turns from green to yellow to red, next to the time left, redrawn every 5 seconds.
6. When the reader's time is up, or they click **Next reader** to finish early, the next reader starts **10 seconds** later. A reader who isn't in the voice channel when their turn is due is skipped.
7. When a turn is due and **nobody is in the queue**, the session waits **5 minutes** for someone to join; a reader who joins then reads 20 seconds later. The session ends when its total time is up, when nobody has joined by the end of that wait (at once if the moderator closed the queue), or when the moderator ends it. The card then shows a summary: why it ended, how many turns were read and how long it lasted.

The card is always the **last message in the channel**: when someone posts below it, the bot posts it again at the bottom and deletes the old one.

## Buttons

Everyone sees every button on the card. Anyone but the moderator who clicks a moderator's button gets a refusal that only they can see.

| Button | Who | What it does |
|---|---|---|
| Join queue | Anyone in the voice channel | Joins the back of the queue. The bot says, privately, your place in it. The reader can join again for another turn. |
| Leave queue | Anyone | Leaves the queue. |
| Next reader | The reader, or the moderator | Ends the turn now: the reader finishes early, or the moderator skips a reader who isn't there. Shown once the session has started. |
| Pause | Moderator | Stops the session's countdown and the reader's timer. The button then reads **Resume**, which carries on where they stopped; the session ends later by the length of the pause. A pause ends by itself after 30 minutes. |
| Close queue | Moderator | Stops anyone else from joining the queue; those in it still read. The button then reads **Reopen queue**. |
| Start session | Moderator | Starts the countdown, once someone is in the queue. The button goes once the session has started. |
| Add time | Moderator | Asks how many minutes to add, before or after the start. A session lasts at most 4 hours in all. |
| Transfer moderator | Moderator | Lets the moderator choose who takes over. The card announces the new moderator. |
| End session | Moderator | Ends the session straight away, or cancels it before the start. There is no confirmation. |

## Limitations

- A channel has one session at a time.
- The bot keeps running sessions in memory. If it restarts, every running session ends, and its last card stays as it was; its buttons then say the session has ended.
- The heads-up is a mention on the card, not a direct message.
- In a busy channel, the card moves down at most once every 2 seconds, so it can be out of sight for that long.

## What the bot stores

The bot keeps a small SQLite database with one row for each session that started: its server, channel, the member who opened it, the times chosen, when it started and ended, and why it ended. It does not store the queue, who read, or any messages, and it doesn't read the messages members post.

## Getting started

1. [Configure](docs/Configure.md): create the bot in Discord, invite it to your server and fill in the `.env` file.
2. [Install](docs/Install.md): install the bot on your own computer and run it there.
3. [Deploy](docs/Deploy.md): run the bot as a service on an Ubuntu 20.04.6 LTS server.

## Development

The project uses [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
uv sync          # install Python 3.14 if needed, and the dependencies
uv run pytest    # run the tests (they don't connect to Discord or wait for timers)
uv run main.py   # run the bot (needs a .env file)
```

These documents describe the design:

- [Features](docs/Features.md): what the bot does, the decisions taken, and the questions still open.
- [Architecture](docs/Architecture.md): the hexagonal design that the code follows.
- [Technology](docs/Technology.md): the libraries and tools used.
