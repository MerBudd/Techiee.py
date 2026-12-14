"""
Reactions cog - Handles reaction-based actions for bot responses.

Features:
- 🗑️ Delete bot response (original author only)
- 🔄 Regenerate response (original author only)
- Ephemeral rejection message for non-authors
"""
import time
from collections import OrderedDict

import discord
from discord.ext import commands


# Maximum number of tracked responses (LRU). Entries are small (IDs only), so 🗑️ keeps working for a long time.
MAX_TRACKED_RESPONSES = 1000
# Regenerate callbacks hold the whole request (history, images, videos), so they are kept far shorter.
MAX_REGENERATE_CALLBACKS = 100
REGENERATE_TTL_SECONDS = 60 * 60


class ResponseTracker:
    """Track bot responses with their original message authors and regenerate callbacks.

    Response info is cheap and kept for MAX_TRACKED_RESPONSES replies. Regenerate callbacks keep the
    request's media in memory, so only the newest MAX_REGENERATE_CALLBACKS from the last
    REGENERATE_TTL_SECONDS are kept; older replies can still be deleted but not regenerated.
    """

    def __init__(self, max_size=MAX_TRACKED_RESPONSES, max_callbacks=MAX_REGENERATE_CALLBACKS, callback_ttl=REGENERATE_TTL_SECONDS):
        self.max_size = max_size
        self.max_callbacks = max_callbacks
        self.callback_ttl = callback_ttl
        # {bot_message_id: tracking_info_dict}
        self._responses = OrderedDict()
        # {bot_message_id: (tracked_at, regenerate_callback)}, oldest first
        self._callbacks = OrderedDict()

    def _release_old_callbacks(self):
        cutoff = time.monotonic() - self.callback_ttl
        while self._callbacks:
            oldest_id, (tracked_at, _) = next(iter(self._callbacks.items()))
            if len(self._callbacks) <= self.max_callbacks and tracked_at >= cutoff:
                break
            del self._callbacks[oldest_id]

    def track(self, bot_message_id: int, author_id: int, original_message, regenerate_callback=None, all_message_ids=None, history_key=None):
        """Track a bot response.

        Args:
            bot_message_id: The message ID to track (usually the last split)
            author_id: Discord user ID of the original author
            original_message: The original Discord message object
            regenerate_callback: Async function to regenerate the response
            all_message_ids: List of all split message IDs (for multi-message responses)
            history_key: Tuple key for message_history (for updating history on delete/regenerate)
        """
        if len(self._responses) >= self.max_size:
            oldest_id, _ = self._responses.popitem(last=False)
            self._callbacks.pop(oldest_id, None)

        self._responses[bot_message_id] = {
            "author_id": author_id,
            "original_message": original_message,
            "all_message_ids": all_message_ids or [bot_message_id],
            "history_key": history_key,
        }
        if regenerate_callback is not None:
            self._callbacks[bot_message_id] = (time.monotonic(), regenerate_callback)
        self._release_old_callbacks()

    def get(self, bot_message_id: int):
        """Get tracking info for a bot message ("regenerate_callback" is None once it has expired)."""
        info = self._responses.get(bot_message_id)
        if info is None:
            return None
        self._release_old_callbacks()
        entry = self._callbacks.get(bot_message_id)
        return {**info, "regenerate_callback": entry[1] if entry else None}

    def remove(self, bot_message_id: int):
        """Remove a tracked response."""
        self._responses.pop(bot_message_id, None)
        self._callbacks.pop(bot_message_id, None)


# Global tracker instance
response_tracker = ResponseTracker()


class Reactions(commands.Cog):
    """Cog for handling reaction-based actions."""
    
    DELETE_EMOJI = "🗑️"
    REGENERATE_EMOJI = "🔄"
    
    def __init__(self, bot):
        self.bot = bot
    
    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        """Handle reaction adds for delete and regenerate actions."""
        # Ignore bot's own reactions
        if payload.user_id == self.bot.user.id:
            return
        
        emoji = str(payload.emoji)
        if emoji not in (self.DELETE_EMOJI, self.REGENERATE_EMOJI):
            return
        
        # Check if this is a tracked bot response
        tracking_info = response_tracker.get(payload.message_id)
        if not tracking_info:
            return
        
        # Get the channel and message
        channel = self.bot.get_channel(payload.channel_id)
        if not channel:
            try:
                channel = await self.bot.fetch_channel(payload.channel_id)
            except discord.NotFound:
                return
        
        try:
            message = await channel.fetch_message(payload.message_id)
        except discord.NotFound:
            response_tracker.remove(payload.message_id)
            return
        
        # Check if the reactor is the original author
        if payload.user_id != tracking_info["author_id"]:
            # Remove their reaction
            try:
                user = await self.bot.fetch_user(payload.user_id)
                await message.remove_reaction(payload.emoji, user)
            except (discord.NotFound, discord.Forbidden):
                pass
            
            # Send ephemeral-like message (delete after a few seconds)
            try:
                await channel.send(
                    f"<@{payload.user_id}> Only the original author can use this reaction.",
                    delete_after=5.0
                )
            except discord.Forbidden:
                pass
            return
        
        # Handle the action
        if emoji == self.DELETE_EMOJI:
            await self._handle_delete(message, tracking_info)
        elif emoji == self.REGENERATE_EMOJI:
            await self._handle_regenerate(message, tracking_info, channel)
    
    async def _handle_delete(self, message: discord.Message, tracking_info: dict):
        """Delete the bot's response (all splits) and update history."""
        from utils.gemini import message_history
        
        # Get all message IDs for this response (handles split messages)
        all_message_ids = tracking_info.get("all_message_ids", [message.id])
        history_key = tracking_info.get("history_key")
        
        # Delete all split messages
        channel = message.channel
        for msg_id in all_message_ids:
            try:
                await channel.get_partial_message(msg_id).delete()
            except (discord.NotFound, discord.Forbidden):
                pass
        
        # Remove from tracker
        response_tracker.remove(message.id)
        
        # Update history: remove the last model response
        if history_key and history_key in message_history:
            history = message_history[history_key]
            # Find and remove the last model response
            for i in range(len(history) - 1, -1, -1):
                if history[i].role == "model":
                    history.pop(i)
                    break
        
    
    async def _handle_regenerate(self, message: discord.Message, tracking_info: dict, channel):
        """Regenerate the bot's response (deletes all splits, updates history)."""
        from utils.gemini import message_history
        from utils.helpers import split_and_send_messages
        
        regenerate_callback = tracking_info.get("regenerate_callback")
        original_message = tracking_info.get("original_message")
        all_message_ids = tracking_info.get("all_message_ids", [message.id])
        history_key = tracking_info.get("history_key")
        
        if not original_message:
            return
        if not regenerate_callback:
            try:
                await message.remove_reaction(self.REGENERATE_EMOJI, original_message.author)
                await channel.send(
                    f"{original_message.author.mention} This reply is too old to regenerate. Send your message again instead.",
                    delete_after=10.0,
                )
            except (discord.NotFound, discord.Forbidden):
                pass
            return
        
        # Remove the regenerate reaction (show we're processing)
        try:
            await message.remove_reaction(self.REGENERATE_EMOJI, self.bot.user)
        except (discord.NotFound, discord.Forbidden):
            pass
        
        try:
            # Show typing indicator while generating
            new_response = None
            async with channel.typing():
                # Call regenerate callback to get new response
                new_response = await regenerate_callback()

            # Keep the old answer (and history) if regeneration failed
            if not new_response or new_response.startswith("❌"):
                await channel.send(
                    f"❌ Couldn't regenerate the response: {(new_response or 'empty response')[:300]}",
                    delete_after=15.0,
                )
                return

            # Delete all old split messages (AFTER typing ends)
            for msg_id in all_message_ids:
                try:
                    await channel.get_partial_message(msg_id).delete()
                except (discord.NotFound, discord.Forbidden):
                    pass
            
            response_tracker.remove(message.id)
            
            # Update history: remove old model response, add new one
            if history_key and history_key in message_history:
                history = message_history[history_key]
                # Find and remove the last model response
                for i in range(len(history) - 1, -1, -1):
                    if history[i].role == "model":
                        history.pop(i)
                        break
                
                # Add the new regenerated response to history
                if new_response:
                    from utils.gemini import create_model_content
                    model_content = create_model_content(new_response)
                    history.append(model_content)
            
            # Send new response (outside typing block to stop indicator)
            from cogs.reactions import add_reaction_buttons
            sent_messages = await split_and_send_messages(
                original_message,
                new_response,
                1900,
                original_message.author.id
            )
            
            # Track new response and add reactions to last split only
            if sent_messages:
                all_ids = [m.id for m in sent_messages]
                last_msg = sent_messages[-1]
                response_tracker.track(
                    bot_message_id=last_msg.id,
                    author_id=original_message.author.id,
                    original_message=original_message,
                    regenerate_callback=regenerate_callback,
                    all_message_ids=all_ids,
                    history_key=history_key
                )
                await add_reaction_buttons(last_msg)
                
        except Exception as e:
            # If regeneration fails, notify the user
            try:
                await channel.send(
                    f"❌ Failed to regenerate response: {str(e)[:100]}",
                    delete_after=10.0
                )
            except discord.Forbidden:
                pass



async def add_reaction_buttons(message: discord.Message):
    """Add delete and regenerate reaction buttons to a message."""
    try:
        await message.add_reaction(Reactions.DELETE_EMOJI)
        await message.add_reaction(Reactions.REGENERATE_EMOJI)
    except (discord.Forbidden, discord.NotFound):
        pass


async def setup(bot):
    """Setup function for loading the cog."""
    await bot.add_cog(Reactions(bot))
