import sys
import asyncio
import random
from telethon import types
from telethon.errors import FloodWaitError
from telethon.tl.functions.messages import GetDialogFiltersRequest
from tg_client import get_client

DRY_RUN = "--dry-run" in sys.argv


def get_peer_id(peer):
    if hasattr(peer, "user_id"):
        return peer.user_id
    if hasattr(peer, "channel_id"):
        return peer.channel_id
    return peer.chat_id


def get_filter_title(f):
    title = getattr(f, "title", None)
    if title is None:
        return None
    if hasattr(title, "text"):
        return title.text
    return str(title)


def dialog_matches_filter(dialog, f):
    """Check if a dialog matches a folder filter (flags + explicit peers)."""
    entity = dialog.entity
    eid = entity.id

    # Check exclude_peers first
    exclude_ids = {get_peer_id(p) for p in getattr(f, "exclude_peers", [])}
    if eid in exclude_ids:
        return False

    # Check explicit include_peers and pinned_peers
    include_ids = {get_peer_id(p) for p in
                   getattr(f, "include_peers", []) + getattr(f, "pinned_peers", [])}
    if eid in include_ids:
        return True

    # Check filter flags
    if isinstance(entity, types.User):
        if entity.bot and getattr(f, "bots", False):
            return True
        if not entity.bot:
            if entity.contact and getattr(f, "contacts", False):
                return True
            if not entity.contact and getattr(f, "non_contacts", False):
                return True
    elif isinstance(entity, (types.Chat, types.ChatForbidden)):
        if getattr(f, "groups", False):
            return True
    elif isinstance(entity, (types.Channel, types.ChannelForbidden)):
        if entity.broadcast and getattr(f, "broadcasts", False):
            return True
        if entity.megagroup and getattr(f, "groups", False):
            return True

    return False


async def main():
    client = get_client("session_archive")
    async with client:
        result = await client(GetDialogFiltersRequest())

        folders = []
        for f in result.filters:
            title = get_filter_title(f)
            if title is None:
                continue
            folders.append((title, f))

        if not folders:
            print("No folders found.")
            return

        # Get main folder dialogs upfront to show counts
        dialogs = [d for d in await client.get_dialogs(folder=0)
                   if d.name != "Telegram"]

        print("Folders:")
        for i, (title, f) in enumerate(folders, 1):
            count = sum(1 for d in dialogs if dialog_matches_filter(d, f) and not d.pinned)
            print(f"  {i}. {title} ({count} chats in main folder)")

        choice = input("\nChoose folder number to archive from main: ")
        try:
            idx = int(choice) - 1
            title, f = folders[idx]
        except (ValueError, IndexError):
            print("Invalid choice.")
            return

        # Get archived dialogs to exclude them
        archived_dialogs = await client.get_dialogs(folder=1)
        archived_ids = {d.entity.id for d in archived_dialogs}

        to_archive = [d for d in dialogs
                      if dialog_matches_filter(d, f) and d.entity.id not in archived_ids]

        print(f"\nChats to archive from '{title}': {len(to_archive)}\n")
        for d in to_archive:
            print(f"  {d.name} (id={d.entity.id})")

        if not to_archive:
            print("Nothing to archive.")
            return

        if DRY_RUN:
            print("\n[DRY RUN] No changes made.")
            return

        confirm = input(f"\nArchive these {len(to_archive)} chats? (y/n): ")
        if confirm.lower() != "y":
            print("Cancelled.")
            return

        for i, d in enumerate(to_archive, 1):
            while True:
                try:
                    await d.archive()
                    print(f"  [{i}/{len(to_archive)}] Archived: {d.name}")
                    if i < len(to_archive):
                        delay = random.uniform(10, 20)
                        remaining = delay
                        while remaining > 0:
                            print(f"\r    waiting {remaining:.1f}s...  ", end="", flush=True)
                            await asyncio.sleep(0.1)
                            remaining -= 0.1
                        print("\r                        \r", end="", flush=True)
                    break
                except FloodWaitError as e:
                    for remaining in range(e.seconds, 0, -1):
                        print(f"\r  Flood wait: {remaining}s left...  ", end="", flush=True)
                        await asyncio.sleep(1)
                    print("\r                                      ", end="\r", flush=True)

        print("\nDone!")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
