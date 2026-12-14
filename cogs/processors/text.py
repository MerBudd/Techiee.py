"""
Text processor cog - chat messages, including inline media from stickers, GIFs, emojis and image links.
"""
from discord.ext import commands
from google.genai.types import Part

from cogs.processors.base import respond_and_send
from utils.config_manager import dynamic_config
from utils.gemini import text_tools
from utils.helpers import MEDIA_LABEL_PATTERN, log_new_message


class TextProcessor(commands.Cog):
    """Cog for processing text messages."""

    def __init__(self, bot):
        self.bot = bot

    async def process(self, message, cleaned_text, settings, reply_chain_context=None, media_parts=None):
        log_new_message("Text", message, cleaned_text)
        media_parts = media_parts or []

        # A message that is only media (or only a media label) gets the default "describe this" prompt.
        text = cleaned_text.strip()
        if media_parts and not text:
            text = dynamic_config.default_image_prompt
        elif media_parts and all(MEDIA_LABEL_PATTERN.match(line) for line in text.splitlines()):
            text = f"{text}\n{dynamic_config.default_image_prompt}"

        user_parts = [Part(text=text or cleaned_text)] + media_parts
        await respond_and_send(message, user_parts, settings, reply_chain_context, tools=text_tools())


async def setup(bot):
    await bot.add_cog(TextProcessor(bot))
