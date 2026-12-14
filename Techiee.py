"""
Techiee Discord Bot - Main Entry Point

A Discord chatbot powered by Google's Gemini AI models.
Developed by Tech (@techgamerexpert) and Budd (@merbudd).
"""
import discord
from discord.ext import commands
import asyncio

from config import discord_bot_token

# Keep bot running 24/7
from keep_alive import keep_alive
keep_alive()

# --- Discord Bot Setup ---

# Only the intents the bot uses. Intents.all() also subscribed to presence events (every status and
# activity change in every server), which the bot never reads.
defaultIntents = discord.Intents.default()
defaultIntents.message_content = True  # read message text in tracked channels, DMs and @mentions
# Keeps the member cache, so messages fetched over REST (reply chains, /context) still show server
# nicknames instead of global names.
defaultIntents.members = True

bot = commands.Bot(
    command_prefix="!",
    intents=defaultIntents,
    help_command=None,
    activity=discord.Activity(
        type=discord.ActivityType.custom,
        name="The best Discord chatbot!"
    )
)

# List of cogs to load - organized by category
COGS = [
    # Error handler - must load first for global error handling
    "cogs.error_handler",
    # Processors - content type handlers
    "cogs.processors.text",
    "cogs.processors.attachments",
    "cogs.processors.youtube",
    "cogs.processors.websites",
    # Router - message dispatcher (must load after processors)
    "cogs.router",
    # Reactions - handles reaction-based actions
    "cogs.reactions",
    # Commands
    "cogs.commands.admin",
    "cogs.commands.admin_config",
    "cogs.commands.general",
    "cogs.commands.settings",
    "cogs.commands.image_gen",
    "cogs.commands.context",
]


async def load_cogs():
    """Load all cogs."""
    for cog in COGS:
        try:
            await bot.load_extension(cog)
            print(f"✅ Loaded cog: {cog}")
        except Exception as e:
            print(f"❌ Failed to load cog {cog}: {e}")


@bot.event
async def on_ready():
    """Called when the bot is ready."""
    print(f'Techiee logged in as {bot.user}')


@bot.event
async def on_disconnect():
    """Called when the bot disconnects."""
    print("⚠️ Bot disconnected from Discord gateway. Will auto-reconnect.")


async def main():
    """Main entry point."""
    async with bot:
        await load_cogs()
        await bot.start(discord_bot_token)


# --- Run Bot ---
if __name__ == "__main__":
    asyncio.run(main())
