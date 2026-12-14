"""
Context command cog - Loads channel messages as temporary context.
"""
import discord
from discord import app_commands
from discord.ext import commands
import asyncio

import aiohttp

from utils.config_manager import dynamic_config
from utils.gemini import set_pending_context, tracked_threads, get_interaction_context_key
from utils.reply_chain import user_context_content


async def fetch_and_format_channel_context(channel, user, bot, count=10, include_user=None, exclude_user=None, current_interaction_id=None):
    """Fetch recent messages from a Discord channel and convert them to Gemini Content objects.
    
    Returns:
        tuple: (raw_messages_list, context_contents_list)
    """
    user_id = user.id
    bot_id = bot.user.id if bot and bot.user else None
    channel_id = channel.id
    is_tracked = channel_id in dynamic_config.tracked_channels or channel_id in tracked_threads

    messages = []
    async for msg in channel.history(limit=count * 3):
        # Skip the command invocation itself (if present)
        if current_interaction_id and msg.interaction_metadata and msg.interaction_metadata.id == current_interaction_id:
            continue
        
        # Apply include_user filter if specified
        if include_user and msg.author.id != include_user.id:
            continue
        
        # Apply exclude_user filter if specified
        if exclude_user and msg.author.id == exclude_user.id:
            continue
        
        # In tracked channels/threads: skip user's own messages
        if is_tracked and msg.author.id == user_id:
            continue
        
        # Skip bot's messages that are replies to the user
        if bot_id and msg.author.id == bot_id:
            if msg.reference and msg.reference.resolved:
                if hasattr(msg.reference.resolved, 'author') and msg.reference.resolved.author.id == user_id:
                    continue
            if user in msg.mentions:
                continue
            if not is_tracked:
                continue
        
        messages.append(msg)
        if len(messages) >= count:
            break

    if not messages:
        return [], []

    messages.reverse()

    async with aiohttp.ClientSession() as session:
        context_contents = list(await asyncio.gather(*(user_context_content(msg, session) for msg in messages)))

    return messages, context_contents


class Context(commands.Cog):
    """Cog for the /context command."""
    
    def __init__(self, bot):
        self.bot = bot
    
    @app_commands.checks.cooldown(1, dynamic_config.cooldowns.get("context", 7))
    @app_commands.command(name='context', description='Load recent channel messages as context so Techiee can reference them.')
    @app_commands.describe(
        count='Number of messages to load (1-50, default 10)',
        lasts_for='Number of your messages this context lasts for (1-20, default 5)',
        include_user='Only include messages from this user (optional)',
        exclude_user='Exclude messages from this user (optional)'
    )
    async def context(self, interaction: discord.Interaction, count: int = 10, lasts_for: int = 5, include_user: discord.User = None, exclude_user: discord.User = None):
        """Load recent channel messages as temporary context for the next prompts."""
        
        # Validate count
        count = max(1, min(50, count))
        # Validate lasts_for
        lasts_for = max(1, min(20, lasts_for))
        
        # Defer with public response (so everyone sees context is loaded)
        await interaction.response.defer(ephemeral=False)
        
        channel_id = interaction.channel.id
        is_tracked = channel_id in dynamic_config.tracked_channels or channel_id in tracked_threads
        is_dm = isinstance(interaction.channel, discord.DMChannel)
        
        try:
            messages, context_contents = await fetch_and_format_channel_context(
                channel=interaction.channel,
                user=interaction.user,
                bot=self.bot,
                count=count,
                include_user=include_user,
                exclude_user=exclude_user,
                current_interaction_id=interaction.id
            )
            
            if not messages:
                filter_note = " (your messages and my replies to you are excluded)" if is_tracked else " (my replies to you are excluded)"
                await interaction.followup.send(
                    f"❌ No messages found to load as context{filter_note}.",
                    ephemeral=False
                )
                return
            
            context_key, scope_msg, _ = get_interaction_context_key(interaction)
            listen_channel = None if (is_tracked or is_dm) else channel_id
            set_pending_context(context_key, context_contents, remaining_uses=lasts_for, listen_channel_id=listen_channel)
            
            auto_respond_note = "\n🎯 **I'll respond to your next messages here without needing @mention!**" if listen_channel else ""
            include_note = "" if is_tracked else " (including your own)"
            
            await interaction.followup.send(
                f"✅ **Context loaded for {interaction.user.mention}!** {len(messages)} message(s){include_note} from this channel are now cached for **{scope_msg}**.\n\n"
                f"📝 **Send your prompts** - the context will be used for your next **{lasts_for}** message(s).{auto_respond_note}",
                ephemeral=False
            )
            
        except discord.Forbidden:
            await interaction.followup.send(
                "❌ I don't have permission to read message history in this channel.",
                ephemeral=False
            )
        except Exception as e:
            await interaction.followup.send(
                f"❌ Error loading context: {str(e)}",
                ephemeral=False
            )


async def setup(bot):
    """Setup function for loading the cog."""
    await bot.add_cog(Context(bot))
