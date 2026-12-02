"""Send messages directly, without depending on a reply target."""


def split_message(text, max_length=3900):
    if max_length <= 0:
        raise ValueError("max_length must be positive")

    # Count UTF-16 code units conservatively.
    chunks = []
    start = 0
    while start < len(text):
        end = start
        units = 0
        while end < len(text):
            width = 2 if ord(text[end]) > 0xFFFF else 1
            if units + width > max_length:
                break
            units += width
            end += 1
        if end == start:
            raise ValueError("max_length too small for a character")
        if end < len(text):
            boundary = text.rfind("\n\n", start, end)
            if boundary > start:
                end = boundary + 2
        chunks.append(text[start:end])
        start = end
    return chunks


async def send_text_to_chat(bot, chat_id, text, *, max_length=3900, **kwargs):
    # No automatic retries: an uncertain Telegram response may already
    # have delivered the message.
    chunks = split_message(text, max_length)
    for index, chunk in enumerate(chunks):
        options = dict(kwargs)
        if index < len(chunks) - 1:
            options.pop("reply_markup", None)
        await bot.send_message(chat_id=chat_id, text=chunk, **options)


async def send_photo_to_chat(bot, chat_id, photo, caption=None, **kwargs):
    return await bot.send_photo(
        chat_id=chat_id, photo=photo, caption=caption, **kwargs
    )


async def send_long_message(telegram_message, text, max_length=3900):
    for chunk in split_message(text, max_length):
        await telegram_message.reply_text(chunk)


async def send_long_message_to_chat(bot, chat_id, text, max_length=3900):
    await send_text_to_chat(bot, chat_id, text, max_length=max_length)
