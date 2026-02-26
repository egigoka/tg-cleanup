import asyncio
from datetime import datetime, timezone, timedelta
from telethon import types
from telethon.tl.functions.messages import GetDialogFiltersRequest
from telethon.tl.functions.account import UpdateNotifySettingsRequest
from telethon.tl.types import InputNotifyPeer, InputPeerNotifySettings
from tg_client import get_client


def classify(entity):
    if isinstance(entity, types.User):
        return "Bots" if entity.bot else "Users"
    elif isinstance(entity, (types.Chat, types.ChatForbidden)):
        return "Groups"
    elif isinstance(entity, (types.Channel, types.ChannelForbidden)):
        return "Channels" if entity.broadcast else "Groups"
    return None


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


def is_muted(dialog):
    ns = dialog.dialog.notify_settings
    return ns.mute_until is not None if ns else False


async def main():
    client = get_client("session_mute_stats")
    async with client:
        dialogs = await client.get_dialogs(folder=0)
        archived = await client.get_dialogs(folder=1)
        all_dialogs = dialogs + archived

        # Get custom folders
        result = await client(GetDialogFiltersRequest())
        folders = []
        for f in result.filters:
            title = get_filter_title(f)
            if title is not None:
                folders.append((title, f))

        # Build per-folder ordered lists of matching dialogs
        folder_members = {}
        for title, f in folders:
            folder_members[title] = [d for d in all_dialogs if dialog_matches_filter(d, f)]

        # Map each dialog to its custom folders with position
        dialog_folders = {}
        for d in all_dialogs:
            matching = []
            for title in folder_members:
                members = folder_members[title]
                for idx, m in enumerate(members, 1):
                    if m.entity.id == d.entity.id:
                        matching.append((title, idx, len(members)))
                        break
            dialog_folders[d.entity.id] = matching

        dialog_pos = {}
        for i, d in enumerate(dialogs, 1):
            dialog_pos[d.entity.id] = (i, len(dialogs), "Main")
        for i, d in enumerate(archived, 1):
            dialog_pos[d.entity.id] = (i, len(archived), "Archive")

        # Classify all dialogs
        categorized = {}
        for d in all_dialogs:
            key = classify(d.entity)
            if key is None:
                continue
            categorized.setdefault(key, []).append(d)

        categories = ["Users", "Bots", "Groups", "Channels"]

        # Print summary
        print(f"\n{'Type':<12} {'Muted':>7} {'Unmuted':>7} {'Total':>7}")
        print("-" * 36)
        total_m, total_u = 0, 0
        for cat in categories:
            items = categorized.get(cat, [])
            m = sum(1 for d in items if is_muted(d))
            u = len(items) - m
            total_m += m
            total_u += u
            print(f"{cat:<12} {m:>7} {u:>7} {len(items):>7}")
        print("-" * 36)
        print(f"{'Total':<12} {total_m:>7} {total_u:>7} {total_m + total_u:>7}")

        # Select type
        print(f"\nSelect type to list:")
        for i, cat in enumerate(categories, 1):
            print(f"  {i}. {cat}")
        print(f"  q. Quit")

        choice = input("\n> ").strip().lower()
        if choice == "q":
            return
        try:
            cat = categories[int(choice) - 1]
        except (ValueError, IndexError):
            print("Invalid choice.")
            return

        items = categorized.get(cat, [])
        muted = [d for d in items if is_muted(d)]
        unmuted = [d for d in items if not is_muted(d)]

        # Select muted/unmuted
        print(f"\n  1. Muted ({len(muted)})")
        print(f"  2. Unmuted ({len(unmuted)})")
        print(f"  3. All ({len(items)})")

        choice2 = input("\n> ").strip()
        if choice2 == "1":
            listing = muted
            label = "Muted"
        elif choice2 == "2":
            listing = unmuted
            label = "Unmuted"
        elif choice2 == "3":
            listing = muted + unmuted
            label = "All"
        else:
            print("Invalid choice.")
            return

        print(f"\n{label} {cat} ({len(listing)}):\n")
        prev_muted = None
        for d in listing:
            m = is_muted(d)
            if prev_muted is not None and prev_muted and not m:
                print(f"\n  --- unmuted ---\n")
            prev_muted = m
            custom = dialog_folders.get(d.entity.id, [])
            folders_str = ", ".join(f"{t} {i}/{n}" for t, i, n in custom) if custom else "none"
            print(f"  {d.name} (id={d.entity.id}) folders: {folders_str}")

        if unmuted:
            print(f"\nMute unmuted chats? (y to go through them, n to skip)")
            if input("> ").strip().lower() == "y":
                mute_until = datetime(2038, 1, 19, tzinfo=timezone.utc)
                for i, d in enumerate(unmuted, 1):
                    custom = dialog_folders.get(d.entity.id, [])
                    folders_str = ", ".join(f"{t} {i}/{n}" for t, i, n in custom) if custom else "none"
                    print(f"\n  [{i}/{len(unmuted)}] {d.name} (id={d.entity.id}) folders: {folders_str}")
                    print(f"  m = mute, s = skip, q = quit")
                    ch = input("  > ").strip().lower()
                    if ch == "q":
                        break
                    if ch == "m":
                        await client(UpdateNotifySettingsRequest(
                            peer=InputNotifyPeer(await client.get_input_entity(d.entity)),
                            settings=InputPeerNotifySettings(mute_until=mute_until),
                        ))
                        print(f"  -> Muted")
                print("\nDone!")


if __name__ == "__main__":
    asyncio.run(main())
