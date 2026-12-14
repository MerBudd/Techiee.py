"""
Reply chain context utility - Fetches Discord reply chain for context.

When a user replies to a message, this utility fetches the parent messages
in the reply chain to provide conversation context to Gemini.
"""
import asyncio

import discord
from google.genai.types import Part, Content


async def context_message_parts(message: discord.Message, session, header: str, include_attachments: bool = True) -> list:
    """Parts describing one Discord message used as context (header text, images, embeds, GIFs, emojis).

    Only image attachments are downloaded; other attachments are named so context stays cheap.
    """
    from utils.gemini import EXTRA_MEDIA_MAX_BYTES, EXTRA_MEDIA_TIMEOUT, attachment_to_parts
    from utils.helpers import extract_media_parts_and_embed_text

    parts = [Part(text=header)]
    image_attachments = []
    for attachment in message.attachments if include_attachments else []:
        if (attachment.content_type or "").startswith("image/"):
            image_attachments.append(attachment)
        else:
            parts.append(Part(text=f"[Attachment: {attachment.filename}]"))

    image_results, (extra_text, extra_parts) = await asyncio.gather(
        asyncio.gather(*(
            attachment_to_parts(a, session, max_bytes=EXTRA_MEDIA_MAX_BYTES, timeout=EXTRA_MEDIA_TIMEOUT)
            for a in image_attachments
        )),
        extract_media_parts_and_embed_text(message, session),
    )
    for attachment, attachment_parts in zip(image_attachments, image_results):
        parts.extend(attachment_parts or [Part(text=f"[Failed to load image: {attachment.filename}]")])
    if extra_text:
        parts.append(Part(text=extra_text))
    parts.extend(extra_parts)
    return parts


def _timestamp(message):
    return message.created_at.strftime("%Y-%m-%d %H:%M:%S UTC")


async def user_context_content(message: discord.Message, session) -> Content:
    """A Discord message as a user-turn context entry (reply chains and /context)."""
    header = (
        f"[CONTEXT MESSAGE from {message.author.display_name} (@{message.author.name}) at {_timestamp(message)}]:\n"
        f"{message.content or '[No text content]'}"
    )
    return Content(role="user", parts=await context_message_parts(message, session, header))


async def format_message_for_context(message: discord.Message, session) -> Content:
    """Format a Discord message from a reply chain as a Gemini Content object."""
    if not message.author.bot:
        return await user_context_content(message, session)

    # Bot replies: name what was sent instead of re-downloading the bot's own attachments.
    header = f"[CONTEXT — Bot's previous response at {_timestamp(message)}]\n{message.content or '[No text content]'}"
    parts = await context_message_parts(message, session, header, include_attachments=False)
    if message.attachments:
        parts.insert(1, Part(text=", ".join(f"[Sent attachment: {a.filename}]" for a in message.attachments)))
    return Content(role="model", parts=parts)


async def _resolve_parent(message: discord.Message):
    """Parent of a reply, from discord.py's cache when possible (no API call)."""
    ref = message.reference
    resolved = ref.resolved or ref.cached_message
    if isinstance(resolved, discord.Message):
        return resolved
    if isinstance(resolved, discord.DeletedReferencedMessage) or ref.message_id is None:
        return None
    try:
        return await message.channel.fetch_message(ref.message_id)
    except (discord.NotFound, discord.Forbidden, discord.HTTPException):
        return None


async def fetch_reply_chain(message: discord.Message, session, max_depth: int = 10) -> list:
    """Fetch the reply chain for a message as Gemini Content objects, oldest first.

    Returns an empty list if the message is not a reply.
    """
    chain_messages = []
    current = message
    while current.reference and len(chain_messages) < max_depth:
        parent = await _resolve_parent(current)
        if parent is None:
            break
        chain_messages.append(parent)
        current = parent

    if not chain_messages:
        return []
    chain_messages.reverse()
    return list(await asyncio.gather(*(format_message_for_context(m, session) for m in chain_messages)))
