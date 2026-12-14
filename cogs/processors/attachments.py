"""
Attachment processor cog - images, video, audio, PDFs and text files (any mix, in one request).
"""
from discord.ext import commands

from cogs.processors.base import respond_and_send
from utils.gemini import prepare_attachment_parts, text_tools
from utils.helpers import log_new_message
from utils.typing import typing_manager


class AttachmentProcessor(commands.Cog):
    """Cog for processing messages with file attachments."""

    def __init__(self, bot):
        self.bot = bot

    async def process(self, message, attachments, cleaned_text, settings, reply_chain_context=None, media_parts=None):
        log_new_message("Attachment", message, cleaned_text)
        print(f"Processing {len(attachments)} attachment(s): {', '.join(a.filename for a in attachments)}", flush=True)

        try:
            user_parts = await prepare_attachment_parts(attachments, cleaned_text, extra_parts=media_parts)
        except Exception as e:
            user_parts = None
            print(f"⚠️ Failed to prepare attachments: {e}", flush=True)

        if not user_parts:
            await typing_manager.force_stop_immediate(message.channel, message.id)
            await message.reply("❌ Unable to download or read any of the attachments.", mention_author=True)
            return

        await respond_and_send(message, user_parts, settings, reply_chain_context, tools=text_tools())


async def setup(bot):
    await bot.add_cog(AttachmentProcessor(bot))
