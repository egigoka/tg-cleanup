from telethon import TelegramClient
from secrets import API_ID, API_HASH

BOT_USERNAME = "@VideoTranslatorrrBot"


def get_client(session_name="session"):
    return TelegramClient(session_name, API_ID, API_HASH,
                           system_lang_code="en-US",
                           lang_code="en-US")
