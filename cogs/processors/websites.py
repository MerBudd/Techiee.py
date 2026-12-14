"""
Website processor cog - Gemini reads the page itself through the native URL context tool.
"""
from discord.ext import commands

from cogs.processors.base import respond_and_send
from utils.gemini import url_tools, website_user_parts


class WebsiteProcessor(commands.Cog):
    """Cog for processing website URLs."""

    def __init__(self, bot):
        self.bot = bot

    async def process(self, message, url, cleaned_text, settings, reply_chain_context=None, media_parts=None):
        print(f"New Website URL FROM: {message.author.name} : {url}", flush=True)
        user_parts = website_user_parts(url, cleaned_text) + list(media_parts or [])
        await respond_and_send(message, user_parts, settings, reply_chain_context, tools=url_tools())


async def setup(bot):
    await bot.add_cog(WebsiteProcessor(bot))
