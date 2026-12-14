"""
YouTube processor cog - Gemini watches public YouTube videos natively from the URL.
"""
from discord.ext import commands

from cogs.processors.base import respond_and_send
from utils.gemini import text_tools, youtube_user_parts


class YouTubeProcessor(commands.Cog):
    """Cog for processing YouTube URLs."""

    def __init__(self, bot):
        self.bot = bot

    async def process(self, message, url, cleaned_text, settings, reply_chain_context=None, media_parts=None):
        print(f"New YouTube URL FROM: {message.author.name} : {url}", flush=True)
        user_parts = youtube_user_parts(url, cleaned_text) + list(media_parts or [])
        await respond_and_send(message, user_parts, settings, reply_chain_context, tools=text_tools())


async def setup(bot):
    await bot.add_cog(YouTubeProcessor(bot))
