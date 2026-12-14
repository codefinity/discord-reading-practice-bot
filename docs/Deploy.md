# Deploy on Ubuntu 20.04.6 LTS

This guide runs the bot on an Ubuntu 20.04.6 LTS server as a systemd service. The service starts the bot when the server boots, and restarts it if it crashes.

## Before you start

You need:

- The bot set up in Discord, with its token. See [Configure](Configure.md), steps 1 and 2.
- An Ubuntu 20.04.6 LTS server that you can reach over SSH with a user that can run `sudo`.
- Outgoing internet access on the server. The bot connects out to Discord, so you don't need to open any incoming ports.

Ubuntu 20.04 comes with Python 3.8, but the bot needs Python 3.14. You will install Python 3.14 with uv, only for the bot's user. Don't install Python with `apt`, and don't change the system's Python.

Run only one copy of the bot with the same token. If the bot is running on your computer, stop it before you start it on the server.

## 1. Install the tools

Install curl and git:

```sh
sudo apt update
sudo apt install -y curl git
```

Install uv into `/usr/local/bin`, so that every user can run it:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
uv --version
```

## 2. Create a user for the bot

```sh
sudo adduser --system --group --home /opt/readingbot readingbot
```

The bot runs as the `readingbot` user, which can't log in. The user's home folder, `/opt/readingbot`, will hold the code, Python and the database.

## 3. Get the code

Open a shell as the bot's user. Run the rest of the commands in steps 3 to 6 in this shell:

```sh
sudo -u readingbot -H bash
cd ~
```

If the code is in a git repository that the server can reach, clone it:

```sh
git clone <repository-url> app
```

Otherwise, copy it from your computer:

1. On your computer, in the project folder, pack the code into an archive. Leave out your `.venv`, `.env` and database:

   ```sh
   tar --exclude=.git --exclude=.venv --exclude=.env --exclude="*.db" --exclude=__pycache__ --exclude=.pytest_cache -czf ../readingbot.tar.gz .
   scp ../readingbot.tar.gz <you>@<server>:/tmp/
   ```

   These commands work in PowerShell on Windows 10 and later, as well as on macOS and Linux.

2. On the server, in the bot user's shell, unpack the archive:

   ```sh
   mkdir app
   tar -xzf /tmp/readingbot.tar.gz -C app
   ```

## 4. Install Python and the libraries

```sh
cd ~/app
uv python install
uv sync --frozen --no-dev
```

- `uv python install` reads `.python-version` and installs Python 3.14 under `/opt/readingbot`. It warns that `/opt/readingbot/.local/bin` is not on your PATH. You can ignore the warning, because the bot runs the Python in `.venv` directly.
- `uv sync` creates `.venv` and installs the exact library versions from `uv.lock`, without the test tools.

## 5. Create the .env file

```sh
cp .env.example .env
chmod 600 .env
nano .env
```

Fill in `DISCORD_TOKEN`, as described in [Configure](Configure.md#3-fill-in-the-env-file). Also set `DATABASE_PATH=/opt/readingbot/bot.db`. This keeps the database outside the `app` folder, so it is safe when you replace the code.

## 6. Try the bot

```sh
.venv/bin/python main.py
```

When the bot logs `Connected as <bot name>`, join a voice channel of your server and type `/readingpractice` in a channel. The bot should open a popup, then post the session's card.

Press **Ctrl+C** to stop the bot, then type `exit` to leave the bot user's shell.

## 7. Run the bot as a service

Run this step as your own user, not in the bot user's shell: the bot's user can't use `sudo`. `whoami` should print your own username, not `readingbot`.

Create the service file:

```sh
sudo tee /etc/systemd/system/readingbot.service > /dev/null <<'EOF'
[Unit]
Description=Reading practice Discord bot
Wants=network-online.target
After=network-online.target

[Service]
User=readingbot
Group=readingbot
WorkingDirectory=/opt/readingbot/app
ExecStart=/opt/readingbot/app/.venv/bin/python main.py
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=full
ProtectHome=yes

[Install]
WantedBy=multi-user.target
EOF
```

Start the service, and set it to start at boot:

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now readingbot
systemctl status readingbot
```

The status should say `active (running)`.

## Everyday tasks

### Read the logs

```sh
journalctl -u readingbot -f          # follow new lines; Ctrl+C to stop
journalctl -u readingbot -b          # everything since the server booted
```

### Restart or stop the bot

```sh
sudo systemctl restart readingbot
sudo systemctl stop readingbot
```

Restarting or stopping the bot ends every session that is running, so pick a moment when nobody is reading. While the bot is stopped, `/readingpractice` doesn't answer.

### Update the bot

Open a shell as the bot's user, and get the new code:

```sh
sudo -u readingbot -H bash
cd ~/app
git pull
```

If you copied the code instead, unpack the new archive over the old files with `tar -xzf /tmp/readingbot.tar.gz -C ~/app`.

Then, still in the bot user's shell, install any new libraries, leave the shell and restart the service:

```sh
uv sync --frozen --no-dev
exit
sudo systemctl restart readingbot
```

### Back up the database

`sqlite3` can copy the database safely while the bot is running:

```sh
sudo apt install -y sqlite3
sudo -u readingbot sqlite3 /opt/readingbot/bot.db ".backup '/opt/readingbot/bot-backup.db'"
```

Copy `bot-backup.db` somewhere off the server.

## Troubleshooting

| Problem | Cause and fix |
|---|---|
| `systemctl status` shows the service restarting again and again | The bot stops at start-up when a setting is wrong. Find the reason with `journalctl -u readingbot -n 50`, then see [Check the settings](Configure.md#4-check-the-settings). |
| `systemctl status` shows `status=200/CHDIR` | The service can't enter its `WorkingDirectory`. The code must be in `/opt/readingbot/app`, as in step 3: `ProtectHome=yes` hides `/home` from the service. |
| `systemctl status` shows `status=203/EXEC` | The service can't run `.venv/bin/python`. Usually `uv python install` and `uv sync` were run as another user. Delete `.venv` and repeat step 4 in the bot user's shell. |
| `/readingpractice` doesn't appear in Discord | The bot was invited without the `applications.commands` scope: invite it again with the link in [Configure](Configure.md#2-invite-the-bot-to-your-server). Or Discord hasn't shown the new command yet: restart your Discord app. |
| Readers in the voice channel are told to join it, or are skipped | The bot can't see the voice channel. Give the bot's role View Channel on it. |
| Members are told the bot is missing permissions | Give the bot's role View Channel, Send Messages (Send Messages in Threads in threads) and Embed Links in that channel. |
| The card stops updating | The log shows the reason, starting with `Could not run the reading session`. If the bot can no longer post in the channel, the log says `Can't post in channel` and the session ends. |
| Two answers to each command | Another copy of the bot is running with the same token, perhaps on your computer. Stop it. |
| `sudo` asks for the password for `readingbot` | You are still in the bot user's shell. Type `exit`, and run the command again as your own user. |
| `uv: command not found` | uv isn't in `/usr/local/bin`. Repeat step 1. |
