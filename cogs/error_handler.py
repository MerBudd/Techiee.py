"""
Error handler cog - Global error handling for app commands.
"""
import traceback

import discord
from discord import app_commands
from discord.ext import commands


class ErrorHandler(commands.Cog):
    """Global error handler for Discord app commands."""
    
    def __init__(self, bot):
        self.bot = bot
        # Register the error handler
        self.bot.tree.on_error = self.on_app_command_error
    
    @staticmethod
    async def _reply(interaction: discord.Interaction, text: str):
        """Send an ephemeral error, whether or not the interaction was already responded to/deferred."""
        try:
            if interaction.response.is_done():
                await interaction.followup.send(text, ephemeral=True)
            else:
                await interaction.response.send_message(text, ephemeral=True)
        except discord.HTTPException:
            pass  # Interaction expired or channel gone: nothing else to do

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        """Handle errors from app commands globally."""
        if isinstance(error, app_commands.CommandOnCooldown):
            await self._reply(interaction, f"⏳ This command is on cooldown! Try again in **{error.retry_after:.1f}** seconds.")
        elif isinstance(error, app_commands.MissingPermissions):
            await self._reply(interaction, "❌ You don't have permission to use this command.")
        elif isinstance(error, app_commands.BotMissingPermissions):
            await self._reply(interaction, "❌ I don't have the required permissions to do that.")
        else:
            # Log unexpected errors with their traceback
            command_name = interaction.command.qualified_name if interaction.command else "unknown"
            print(f"⚠️ App command error in /{command_name}: {error}", flush=True)
            traceback.print_exception(type(error), error, error.__traceback__)
            await self._reply(interaction, "❌ An error occurred while processing this command.")


async def setup(bot):
    """Setup function for loading the cog."""
    await bot.add_cog(ErrorHandler(bot))
