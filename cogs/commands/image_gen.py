"""
Image command cog - generate and edit images with Nano Banana models.
"""
import asyncio
import mimetypes
from io import BytesIO

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from utils.config_manager import dynamic_config
from utils.gemini import (
    detect_mime_type,
    download_attachment,
    generate_or_edit_image,
    get_context_settings,
    get_interaction_context_key,
    get_model_display_name,
    is_advanced_image_model,
)

# Raster formats Nano Banana accepts as input images.
INPUT_IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp", "image/heic", "image/heif", "image/gif"}


async def _download_images(attachments):
    """Download attachments concurrently. Returns a list of (bytes, mime_type)."""
    async with aiohttp.ClientSession() as session:
        results = await asyncio.gather(*(download_attachment(att, session) for att in attachments))
    for att, (data, _) in zip(attachments, results):
        if not data:
            raise RuntimeError(f"Failed to download {att.filename}")
    return results


class ImageGen(commands.Cog):
    """Cog for the image generation command."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.checks.cooldown(1, dynamic_config.cooldowns.get("image", 30))
    @app_commands.command(name='image', description='Generate or edit images with AI (multiple inputs, masks, transparency).')
    @app_commands.describe(
        prompt='What to generate, or how to edit the image(s)',
        image1='Image to edit (optional; with a mask, this is the image that gets edited)',
        image2='Second reference image (optional)',
        image3='Third reference image (optional)',
        mask='PNG mask for image1: white = edit, black = keep (Nano Banana 3 only)',
        aspect_ratio='Output aspect ratio (edits keep the input shape by default)',
        resolution='Output resolution (default 1K)',
        transparent='Transparent PNG background (Nano Banana 3 only)',
    )
    @app_commands.choices(
        aspect_ratio=[
            app_commands.Choice(name='1:1 - Square', value='1:1'),
            app_commands.Choice(name='16:9 - Landscape', value='16:9'),
            app_commands.Choice(name='9:16 - Portrait', value='9:16'),
            app_commands.Choice(name='4:3 - Standard', value='4:3'),
            app_commands.Choice(name='3:4 - Standard Portrait', value='3:4'),
            app_commands.Choice(name='3:2 - Photo', value='3:2'),
            app_commands.Choice(name='2:3 - Photo Portrait', value='2:3'),
            app_commands.Choice(name='4:5 - Social Portrait', value='4:5'),
        ],
        resolution=[
            app_commands.Choice(name='1K (fastest)', value='1K'),
            app_commands.Choice(name='2K', value='2K'),
            app_commands.Choice(name='4K (slow, large file)', value='4K'),
        ],
    )
    async def image_command(
        self,
        interaction: discord.Interaction,
        prompt: str,
        image1: discord.Attachment = None,
        image2: discord.Attachment = None,
        image3: discord.Attachment = None,
        mask: discord.Attachment = None,
        aspect_ratio: app_commands.Choice[str] = None,
        resolution: app_commands.Choice[str] = None,
        transparent: bool = False,
    ):
        """Generate or edit images using AI."""
        await interaction.response.defer()

        try:
            settings_key, _, _ = get_interaction_context_key(interaction)
            image_model = get_context_settings(settings_key).get("image_model") or dynamic_config.default_image_model

            inputs = [att for att in (image1, image2, image3) if att is not None]
            for att in inputs:
                if detect_mime_type(att.content_type, att.filename) not in INPUT_IMAGE_MIMES:
                    await interaction.followup.send(f"❌ `{att.filename}` isn't a supported image (use PNG, JPEG, WEBP, HEIC or GIF).")
                    return

            if (mask or transparent) and not is_advanced_image_model(image_model):
                feature = "Masked edits" if mask else "Transparent backgrounds"
                await interaction.followup.send(
                    f"❌ {feature} need Nano Banana 3, but this context uses **{get_model_display_name(image_model, dynamic_config.image_models)}**. "
                    "Switch models in `/settings`."
                )
                return
            if mask:
                if image1 is None:
                    await interaction.followup.send("❌ A mask needs `image1`: the image to edit.")
                    return
                if detect_mime_type(mask.content_type, mask.filename) != "image/png":
                    await interaction.followup.send("❌ The mask must be a PNG (lossless) with the same size as `image1`.")
                    return

            downloads = await _download_images(inputs + ([mask] if mask else []))
            images = downloads[:len(inputs)]
            mask_image = downloads[-1] if mask else None

            print(f"Image request from {interaction.user.name} ({image_model}): {prompt}", flush=True)
            text_response, generated = await generate_or_edit_image(
                prompt=prompt,
                images=images or None,
                aspect_ratio=aspect_ratio.value if aspect_ratio else None,
                image_model=image_model,
                mask=mask_image,
                image_size=resolution.value if resolution else None,
                transparent=transparent,
            )

            files = [
                discord.File(BytesIO(data), filename=f"generated_image_{i + 1}{mimetypes.guess_extension(mime) or '.png'}")
                for i, (data, mime) in enumerate(generated[:10])  # Discord allows 10 files per message
            ]
            content = text_response[:2000] if text_response else None

            if files:
                try:
                    await interaction.followup.send(content=content, files=files)
                except discord.HTTPException as e:
                    if e.status == 413:
                        await interaction.followup.send("❌ The image is too large to upload here. Try a lower resolution.")
                    else:
                        raise
            else:
                await interaction.followup.send(content or "❌ No image or text was generated. Please try again.")

        except Exception as e:
            await interaction.followup.send(f"❌ Error generating image: {str(e)[:1900]}")


async def setup(bot):
    """Setup function for loading the cog."""
    await bot.add_cog(ImageGen(bot))
