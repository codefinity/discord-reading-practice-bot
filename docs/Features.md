# Features of the BOT

## 1. Open a session with /readingpractice
A member opens a reading session in a channel with the `/readingpractice` command. The session runs in that channel: a text channel, a voice channel's text chat or a thread. A channel has one session at a time; a second `/readingpractice` there is refused until the first ends. The command does not work in direct messages.
Before opening the popup, the bot checks that it can post in the channel (View Channel, Send Messages or Send Messages in Threads, Embed Links) and says which permissions it is missing if not.

Each session is for the members of one **voice channel**, where the group reads aloud. Used in a voice channel's text chat, `/readingpractice` takes that voice channel. Used anywhere else, it takes the voice channel the moderator is in at that moment, and it is refused if the moderator is in none. The voice channel stays the same for the whole session, and the card shows it.

## 2. The member who opens it is the moderator
The member who used `/readingpractice` becomes the session's moderator. Only the moderator can use the moderator's buttons (Start session, Pause, Close queue, and features 4, 5 and 10). Everyone sees every button; anyone else who clicks a moderator's button gets a private refusal. The moderator can read too.

## 3. Ask for the times
`/readingpractice` opens a popup that asks for:

a. The total time of the session: from 2 to 240 minutes.
b. The time for each reader: from 30 seconds to 60 minutes, and no longer than the session.

Both are typed as minutes (`30`) or minutes and seconds (`1:30`). Both are required. A wrong value is refused with a message that gives the range, and no session opens.

When the popup is submitted, the bot posts the session's **card** in the channel. The session waits there, with its total time not yet counting down, while readers join the queue.

## Start the session
The moderator's blue **Start session** button starts the session: its total time starts counting down, and the first turn starts **20 seconds** later, so the first reader is told as early as every other (see 11). The button is refused while nobody is in the queue: there would be nobody to read. Once the session has started, the button is no longer on the card.

A session its moderator doesn't start within **15 minutes** is cancelled, so that a forgotten session doesn't hold its channel. The card says when that will happen.

## The card
The card is the session's only message. It shows the moderator, the voice channel, the time for each reader, the session's time, who is reading, and the queue. Once the session has started, it shows the **session's time counting down**: a bar of 10 blue squares that shrinks, the time left and the time the session ends.

The card stays the **last message in the channel**. When anyone else posts in the channel, the bot posts the card again below their message and deletes the old one, at most once every 2 seconds, so a busy channel doesn't hit Discord's rate limits.

What the bot has to tell members (that their turn is coming, that it has started, that a turn was skipped or finished early, that they are the new moderator) is the line of text above the card. The bot posts the card again to mention them, because editing a message doesn't notify anyone. When the card moves down because someone posted, the line stays, but nobody is mentioned again.

## 4. Transfer the moderator
The moderator's **Transfer moderator** button shows them, privately, a member picker. The member they choose becomes the moderator, and the old moderator loses the controls. The card announces the change, mentioning the new moderator. A bot, or someone no longer in the server, can't be chosen, and the moderator can't choose themselves.

## 5. Add time
The moderator's **Add time** button opens a popup that asks how many minutes to add (at least 1). The session ends that much later; before it starts, it will last that much longer. A session lasts at most **4 hours** in all, extensions included; the popup says how much can still be added. If the reader's turn had been cut short by the session's end (see 12), it gets back the time it lost.

## 6. Join the queue
The **Join queue** button puts the member at the back of the queue, and tells them privately their place in it. Only members in the session's voice channel can join; anyone else is told, privately, which voice channel to join first. A member is in the queue at most once. The member reading now may join again, for another turn after the others.

## 7. Leave the queue
The **Leave queue** button takes the member out of the queue. Everyone behind them moves up.

## Close the queue
The moderator's **Close queue** button closes the queue, before or after the start: nobody else can join it, and that includes the reader joining again for another turn. Members already in the queue keep their places and read as usual, and they can still leave. On the card, **Join queue** is greyed out, the queue says it is closed, and the line above the card tells everyone. The button then reads **Reopen queue**, which lets members join again.

Once everyone in a closed queue has read, the next turn finds the queue empty and the session ends at once, without the 5-minute wait of feature 12, since nobody can join; the summary says the queue was closed.

## 8. Visual timer
When a reader's turn starts, the bot posts the card again at the bottom of the channel, mentioning the reader ("it's your turn to read! You have 3:00."), and deletes the old card. The card shows the reader with a timer: a bar of 10 squares and the time left (3:00, 2:55, ...), redrawn every 5 seconds with the session's countdown. The bar shrinks as time runs out, and turns from green to yellow (half the time left) to red (the last fifth). Discord limits how often a bot can edit a message, so it can't be redrawn every second. The times the card shows as "in 2 minutes" count down by themselves.

## 9. 10 seconds between readers
The next turn starts 10 seconds after the previous one ends, including a turn ended early.

## Next reader: finish early, or skip
Once the session has started, the card has a **Next reader** button in place of **Start session**. The reader can click it to finish their turn early ("finished reading"), and the moderator can click it to skip a reader who isn't there ("skipped A's turn"). Anyone else is refused, and so is a click between turns. The next turn starts 10 seconds later, and its reader is told at once if they haven't been already.

## Readers who aren't in the voice channel
Readers keep their place in the queue if they leave the voice channel. But a reader who isn't in the session's voice channel when their turn is due is **skipped**: they leave the queue, the card says so, and the next reader in the voice channel reads straight away. They can join the queue again once they are back. The heads-up 20 seconds before still goes to them, so they have time to come back.

## Pause and resume
Once the session has started, the moderator's **Pause** button pauses it: the session's countdown and the reader's timer stop where they are, no turn starts or ends, and nobody is told their turn is coming. The card turns grey, says "paused", and shows the frozen times. The line above the card tells everyone.

The button then reads **Resume**. Resuming carries on from where the pause stopped everything: the reader keeps the time they had left, and is mentioned so they carry on reading; the session ends later by the length of the pause.

During a pause, members can still join and leave the queue, and the moderator can still add time, close the queue, skip the reader with **Next reader** (the next turn then starts 10 seconds after the session resumes), hand over or end the session.

A pause lasts at most **30 minutes**. Then the session resumes by itself, so that a forgotten pause doesn't hold the channel; the card says when. The moderator can pause again.

## 10. End the session
The moderator's red **End session** button ends the session at once, with no confirmation; before the start, it cancels the session. The card then turns into a summary (who ended it, how many turns were read, how long it lasted) and loses its buttons.

## 11. Tell the next reader 20 seconds before their turn
20 seconds before a turn starts, the bot posts the card again with a line that mentions the first member in the queue ("you're reading next! Your turn starts in 20 seconds."). When their turn starts, that line is replaced. A member who joins, or becomes first because someone left, less than 20 seconds before the turn is told straight away. If the session will end before that turn (see 12), nobody is told.

## 12. End the session when the queue is empty
When a turn is due and nobody is in the queue (or nobody in it is in the voice channel), the session **waits 5 minutes** for someone to join. The line above the card says so, and the card says when the session will end. A member who joins during the wait is told at once that they're reading next, and their turn starts 20 seconds later. If nobody joins in those 5 minutes, the session ends.

The session's time keeps counting down during the wait, so the session can still end sooner because its time is up (see below). A pause stops the wait too. With the queue closed, nobody can join, so the session ends at once instead of waiting.

The session also ends when its total time is up. A turn never runs past the session's end: it is cut short. No turn starts with less than 30 seconds left; the session ends instead.

When the session ends, for any reason, the card turns into a summary that says why. If someone has posted below the card, the summary is posted at the bottom instead, and the card is deleted.

## Records
The bot keeps a record of each session that started in its database: the channel, who opened it, the times chosen (with any time added before the start), when it started and ended, and why it ended. A session cancelled before it started is not recorded. The bot does not record the queue, who read, or any message.

## Decisions made without the user (change them if needed)
- The first turn starts 20 seconds after **Start session**, and **Start session** is refused while the queue is empty.
- A session not started within 15 minutes is cancelled (`START_TIME_LIMIT`).
- The card moves back to the bottom of the channel after any message, at most once every 2 seconds (`REPOST_INTERVAL`). The bot reads no message's content to do so.
- The ranges: 2 to 240 minutes for a session, 30 seconds to 60 minutes for each reader, at most 4 hours in all, at least 1 minute added at a time.
- The heads-up is a mention on the card, not a direct message: direct messages fail for members who have turned them off.
- A closed queue can be reopened. Closing it keeps everyone already in it, and leaving still works.
- A pause stops both timers and moves the session's end later; it ends by itself after 30 minutes (`MAX_PAUSE_TIME`), when the session resumes rather than ends, so the database needs no new end reason. A session can't be paused before it starts.
- During the 5-minute wait for readers (`EMPTY_QUEUE_WAIT`), the session's time keeps counting down; a reader who joins reads 20 seconds later; a closed queue doesn't wait.
- One **Next reader** button serves both the reader (finish early) and the moderator (skip). A skipped reader leaves the queue; they can join again.
- The moderator doesn't need to be in the voice channel, unless they read.
- Anyone can use `/readingpractice`. Server admins can restrict it to some roles or channels in **Server Settings > Integrations**.

## Decisions taken with the user
- With nobody in the queue, the session waits 5 minutes for someone to join before it ends.
- The moderator can pause the session and resume it.
- The moderator can close the queue, so that nobody else can join it.
- A reader can finish their turn early, and the moderator can skip a reader who isn't there.
- Readers must be in a voice channel to join the queue: the session's voice channel, as feature 1 describes.
- A reader who left the voice channel keeps their place, but is skipped if they aren't back when their turn is due.

## Open questions
- If the bot restarts, every running session ends, and its last card stays in the channel as it was (its buttons say the session has ended). Should sessions survive a restart?
