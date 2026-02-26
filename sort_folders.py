import asyncio
from telethon import types
from telethon.errors import FloodWaitError
from telethon.tl.functions.messages import GetDialogFiltersRequest, UpdateDialogFilterRequest
from telethon.tl.functions.contacts import BlockRequest
from telethon.tl.types import InputPeerUser, InputPeerChat, InputPeerChannel
from tg_client import get_client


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
    entity = dialog.entity
    eid = entity.id

    exclude_ids = {get_peer_id(p) for p in getattr(f, "exclude_peers", [])}
    if eid in exclude_ids:
        return False

    include_ids = {get_peer_id(p) for p in
                   getattr(f, "include_peers", []) + getattr(f, "pinned_peers", [])}
    if eid in include_ids:
        return True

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


def entity_to_input_peer(entity):
    if isinstance(entity, types.User):
        return InputPeerUser(entity.id, entity.access_hash)
    elif isinstance(entity, types.Chat):
        return InputPeerChat(entity.id)
    elif isinstance(entity, (types.Channel, types.ChannelForbidden)):
        return InputPeerChannel(entity.id, entity.access_hash)
    raise ValueError(f"Unknown entity type: {type(entity)}")


async def add_to_folder(client, dialog, folder_filter):
    """Add a dialog's peer to a folder's include_peers and update the filter."""
    peer = entity_to_input_peer(dialog.entity)
    folder_filter.include_peers.append(peer)
    while True:
        try:
            await client(UpdateDialogFilterRequest(
                id=folder_filter.id,
                filter=folder_filter,
            ))
            return
        except FloodWaitError as e:
            for remaining in range(e.seconds, 0, -1):
                print(f"\r  Flood wait: {remaining}s left...  ", end="", flush=True)
                await asyncio.sleep(1)
            print("\r  Retrying...                        ", end="", flush=True)


SKIP_FOLDERS = {"🧑", "🧟", "Остальное"}
ALSO_SKIP_IF_IN = {"🧑"}


async def get_folders_and_items(client):
    """Fetch folders, dialogs, and unsorted items. Returns (target_folders, items)."""
    result = await client(GetDialogFiltersRequest())

    all_folders = []
    source_filter = None
    for f in result.filters:
        title = get_filter_title(f)
        if title is None:
            continue
        if title == "Остальное":
            source_filter = f
        all_folders.append((title, f))

    if source_filter is None:
        print("Folder 'Остальное' not found.")
        return None, None

    target_folders = [(t, f) for t, f in all_folders if t not in SKIP_FOLDERS]
    if not target_folders:
        print("No target folders available.")
        return None, None

    dialogs = await client.get_dialogs(folder=0)

    # Collect IDs in target folders AND in ALSO_SKIP_IF_IN folders
    already_sorted_ids = set()
    skip_filters = [(t, f) for t, f in all_folders if t in ALSO_SKIP_IF_IN]
    for d in dialogs:
        for _, tf in target_folders + skip_filters:
            if dialog_matches_filter(d, tf):
                already_sorted_ids.add(d.entity.id)
                break

    items = [d for d in dialogs
             if dialog_matches_filter(d, source_filter)
             and d.entity.id not in already_sorted_ids]

    return target_folders, items


async def interactive(client):
    target_folders, items = await get_folders_and_items(client)
    if target_folders is None:
        return

    if not items:
        print("No unsorted chats in 'Остальное'.")
        return

    print(f"\nUnsorted chats in 'Остальное': {len(items)}")
    print(f"Target folders: {', '.join(t for t, _ in target_folders)}")
    print("Commands: folder number to move, 's' to skip, 'q' to quit\n")

    for i, d in enumerate(items, 1):
        print(f"--- [{i}/{len(items)}] {d.name} (id={d.entity.id}) ---")
        for j, (title, _) in enumerate(target_folders, 1):
            print(f"  {j}. {title}")
        print(f"  s. Skip")
        print(f"  q. Quit")

        choice = input("  > ").strip().lower()
        if choice == "q":
            print("Quitting.")
            return
        if choice == "s":
            continue

        try:
            tidx = int(choice) - 1
            target_title, target_filter = target_folders[tidx]
        except (ValueError, IndexError):
            print("  Invalid, skipping.")
            continue

        await add_to_folder(client, d, target_filter)
        print(f"  -> Moved to '{target_title}'")

    print("\nDone!")


async def show_one(client):
    target_folders, items = await get_folders_and_items(client)
    if target_folders is None:
        return

    if not items:
        print("No unsorted chats in 'Остальное'.")
        return

    d = items[0]
    print(f"Chat: {d.name}")
    print(f"ID: {d.entity.id}")
    print(f"Unsorted remaining: {len(items)}")

    print(f"\nLast 5 messages:")
    messages = await client.get_messages(d.entity, limit=50)
    content_messages = [m for m in messages if m.text or m.media][:5]
    for msg in reversed(content_messages):
        sender = ""
        if msg.sender:
            sender = getattr(msg.sender, "first_name", "") or getattr(msg.sender, "title", "") or ""
        text = msg.text or f"[{msg.media.__class__.__name__}]" if msg.media else "[empty]"
        print(f"  [{sender}]: {text}")

    print(f"\nTarget folders:")
    for j, (title, _) in enumerate(target_folders, 1):
        print(f"  {j}. {title}")

    print(f"\nUsage: python3 sort_folders.py {d.entity.id} <folder_name>")


async def move_chat(client, chat_id, folder_name):
    target_folders, items = await get_folders_and_items(client)
    if target_folders is None:
        return

    # Find target folder by name
    target_filter = None
    target_title = None
    for t, f in target_folders:
        if t == folder_name:
            target_filter = f
            target_title = t
            break
    if target_filter is None:
        print(f"Folder '{folder_name}' not found. Available:")
        for t, _ in target_folders:
            print(f"  {t}")
        return

    # Find dialog by chat ID
    dialog = None
    for d in items:
        if d.entity.id == chat_id:
            dialog = d
            break
    if dialog is None:
        print(f"Chat id={chat_id} not found in unsorted 'Остальное'.")
        return

    await add_to_folder(client, dialog, target_filter)
    print(f"Moved '{dialog.name}' (id={chat_id}) -> '{target_title}'")


async def unsubscribe(client, chat_id):
    dialogs = await client.get_dialogs(folder=0)
    dialog = None
    for d in dialogs:
        if d.entity.id == chat_id:
            dialog = d
            break
    if dialog is None:
        print(f"Chat id={chat_id} not found.")
        return

    entity = dialog.entity
    if isinstance(entity, (types.Channel, types.ChannelForbidden)):
        await client.delete_dialog(entity)
        print(f"Left channel: {dialog.name} (id={chat_id})")
    elif isinstance(entity, (types.Chat, types.ChatForbidden)):
        await client.delete_dialog(entity)
        print(f"Left group: {dialog.name} (id={chat_id})")
    elif isinstance(entity, types.User):
        await client(BlockRequest(id=entity))
        await client.delete_dialog(entity)
        print(f"Blocked and deleted dialog: {dialog.name} (id={chat_id})")
    else:
        print(f"Unknown entity type: {type(entity)}")


async def main():
    import sys
    client = get_client("session_sort")
    async with client:
        if "--show-one" in sys.argv:
            await show_one(client)
        elif "--unsubscribe" in sys.argv:
            argv = [a for a in sys.argv[1:] if a != "--unsubscribe"]
            if not argv:
                print("Usage: sort_folders.py <chat_id> --unsubscribe")
                return
            chat_id = int(argv[0])
            await unsubscribe(client, chat_id)
        elif len(sys.argv) == 3:
            # sort_folders.py <chat_id> <folder_name>
            chat_id = int(sys.argv[1])
            folder_name = sys.argv[2]
            await move_chat(client, chat_id, folder_name)
        else:
            await interactive(client)


if __name__ == "__main__":
    asyncio.run(main())
