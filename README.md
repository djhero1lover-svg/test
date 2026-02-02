# e621 to Bluesky Bot

A small Python script that searches e621 for specific tags and posts the first supported image to Bluesky.

## Setup

1. Install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

2. Set environment variables:

```bash
export E621_USER_AGENT="e621-bluesky-bot/1.0 (your-email@example.com)"
export E621_USER="your-e621-username"        # optional but recommended
export E621_API_KEY="your-e621-api-key"       # optional but recommended
export BLUESKY_HANDLE="you.bsky.social"
export BLUESKY_PASSWORD="your-app-password"
```

3. Run the bot (defaults to scanning up to 10 posts every 5 minutes):

```bash
python bot.py "tag_one" "tag_two" --text "Posting from e621"
```

To override the poll interval (in seconds) and avoid reposting the same e621 IDs:

```bash
python bot.py "tag_one" "tag_two" --interval 3600 --state-file .e621_state.txt
```

To automatically block any accounts that follow the bot:

```bash
python bot.py "tag_one" "tag_two" --block-followers --block-state-file .bluesky_blocked.txt
```

## Notes

- JPG, PNG, and GIF images are uploaded; MP4/WebM videos are posted as links.
- The script scans up to `--limit` posts to find a supported image.
- e621 requires a descriptive `User-Agent` header.
- Posted IDs are stored in `--state-file` (or `E621_BOT_STATE_FILE`) to avoid reposts.
- Bluesky credentials are read from `BLUESKY_HANDLE` and `BLUESKY_PASSWORD`.
- The post text includes the first artist tag from e621 (if present).
- Blocked Bluesky DIDs are stored in `--block-state-file` (or `BLUESKY_BLOCK_STATE_FILE`).

## Disclaimer

Make sure you comply with the terms of service for both e621 and Bluesky before using this script.
