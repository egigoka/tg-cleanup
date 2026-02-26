# tg-cleanup

CLI tools for bulk Telegram chat management using [Telethon](https://github.com/LonamiWebs/Telethon).

## Setup

```bash
pip install telethon
```

Create `secrets.py`:

```python
API_ID = 12345
API_HASH = "your_api_hash"
```

Get your API credentials at https://my.telegram.org.

Each script uses its own session file, so they can run in parallel without locking each other.

## Scripts

### archive_main.py

Bulk archive chats from a selected folder.

```bash
python3 archive_main.py            # interactive
python3 archive_main.py --dry-run  # preview only
```

- Lists all folders with chat counts
- Pick a folder, review the list, confirm to archive
- Skips pinned chats and already-archived chats
- Random 10-20s delays between operations to avoid Telegram flood bans
- Auto-waits through `FloodWaitError` with countdown timer

### sort_folders.py

Sort chats from the "Остальное" folder into other custom folders.

```bash
python3 sort_folders.py                          # interactive mode
python3 sort_folders.py --show-one               # show first unsorted chat with last 5 messages
python3 sort_folders.py <chat_id> <folder_name>  # move a specific chat
python3 sort_folders.py <chat_id> --unsubscribe  # leave/delete a chat
```

### mute_stats.py

View mute/unmute statistics and selectively mute chats.

```bash
python3 mute_stats.py
```

- Shows muted/unmuted counts by type (Users, Bots, Groups, Channels)
- Drill down into any category to see the full list with folder positions
- Selectively mute unmuted chats one by one

## Flood limits

Telegram rate-limits bulk operations aggressively. The scripts handle `FloodWaitError` automatically with countdown timers. Archive operations use random delays to reduce the chance of hitting limits.
