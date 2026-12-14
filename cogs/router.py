"""
Router cog - Routes incoming messages to appropriate processor cogs.
"""
import discord
from discord.ext import commands
import asyncio
import aiohttp

from utils.config_manager import dynamic_config
from utils.helpers import clean_discord_message, extract_url, is_youtube_url, is_image_url, extract_media_parts_and_embed_text
from utils.gemini import tracked_threads, get_settings, has_auto_respond_for_channel

from utils.reply_chain import fetch_reply_chain


async def _optional(coro, default, what):
    """Context and inline media are extras: on failure, answer the message without them."""
    try:
        return await coro
    except Exception as e:
        print(f"⚠️ Failed to {what}: {e}", flush=True)
        return default


class Router(commands.Cog):
    """Cog for routing messages to the appropriate processor."""
    
    def __init__(self, bot):
        self.bot = bot
    
    @commands.Cog.listener()
    async def on_message(self, message):
        """Listen for messages and spawn processing task."""
        asyncio.create_task(self.route_message(message))
    
    async def route_message(self, message):
        """Route incoming messages to the appropriate processor cog."""
        try:
            # If the message is from us, we may need to refresh typing indicators
            # because Discord clears all typing status when a bot sends a message.
            if message.author == self.bot.user:
                from utils.typing import typing_manager
                await typing_manager.refresh_if_active(message.channel)
                return

            # Ignore mention everyone
            if message.mention_everyone:
                return
            
            # Ignore other bots
            if message.author.bot:
                return
            
            # Check if bot was mentioned in the message
            bot_mentioned = self.bot.user in message.mentions
            
            # Check if user has pending context for this channel (auto-respond without @mention)
            has_context_for_channel = has_auto_respond_for_channel(message.author.id, message.channel.id)

            # Check if the message is a DM, in tracked channels/threads, mentions the bot, or has pending context for this channel
            if isinstance(message.channel, discord.DMChannel) or message.channel.id in dynamic_config.tracked_channels or message.channel.id in tracked_threads or bot_mentioned or has_context_for_channel:
                import time as _time
                _process_start = _time.monotonic()
                cleaned_text = clean_discord_message(message.content)
                settings = get_settings(message)

                from utils.typing import typing_manager
                await typing_manager.start_typing(message.channel, message.id)
                try:
                    async with aiohttp.ClientSession() as session:
                        # Reply chain and inline media (GIFs, emojis, embeds, image links) download in parallel.
                        reply_chain_context, (extra_text, media_parts) = await asyncio.gather(
                            _optional(fetch_reply_chain(message, session), [], "fetch reply chain"),
                            _optional(extract_media_parts_and_embed_text(message, session), ("", []), "extract inline media"),
                        )
                    if reply_chain_context:
                        print(f"📎 Fetched reply chain with {len(reply_chain_context)} messages", flush=True)

                    enriched_text = f"{cleaned_text}\n{extra_text}" if cleaned_text and extra_text else (cleaned_text or extra_text)

                    if message.attachments:
                        processor = self.bot.get_cog('AttachmentProcessor')
                        if processor:
                            await processor.process(message, message.attachments, enriched_text, settings, reply_chain_context, media_parts)
                        return

                    url = extract_url(cleaned_text)
                    if url and not is_image_url(url):
                        print(f"Got URL: {url}", flush=True)
                        processor = self.bot.get_cog('YouTubeProcessor' if is_youtube_url(url) else 'WebsiteProcessor')
                        if processor:
                            await processor.process(message, url, enriched_text, settings, reply_chain_context, media_parts)
                        return

                    # Regular conversation (stickers, GIFs, embeds, emojis and image links ride along as media)
                    text_processor = self.bot.get_cog('TextProcessor')
                    if text_processor:
                        await text_processor.process(message, enriched_text, settings, reply_chain_context, media_parts)
                finally:
                    # Safety net: force-stop typing if still active
                    # (Normally, retry.py already stops typing right before sending messages)
                    await typing_manager.force_stop_immediate(message.channel, message.id)
                    _total_elapsed = _time.monotonic() - _process_start
                    print(f"⏱️ Total processing time for {message.author.name}: {_total_elapsed:.2f}s", flush=True)
        except Exception as e:
            import traceback
            print(f"🚨 CRITICAL ERROR IN ROUTER.PY: {e}", flush=True)
            traceback.print_exc()


async def setup(bot):
    """Setup function for loading the cog."""
    await bot.add_cog(Router(bot))
