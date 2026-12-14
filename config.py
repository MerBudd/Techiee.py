# =============================================================================
# TECHIEE CONFIGURATION
# =============================================================================
# This file contains all configurable settings for Techiee.
# User-editable settings are at the top, internal settings are at the bottom.
# =============================================================================

# Dependencies
from google.genai.types import (
    HarmCategory,
    HarmBlockThreshold,
    SafetySetting,
    GenerateContentConfig,
    ThinkingConfig,
    Tool,
    GoogleSearch,
    UrlContext,
)
import os
from dotenv import load_dotenv
from datetime import datetime
load_dotenv()

# =============================================================================
# USER-EDITABLE SETTINGS
# =============================================================================

# --- Model Selection ---
# Text generation models. The first model in the list will be used as default.
# User can select what model to use with /model or using /settings.
text_models = {
    "gemini-3.5-flash-lite": {
        "name": "Gemini 3.5 Flash-Lite (Fast, low latency)",
        "description": "Blazingly fast and efficient, perfect for quick chats and simple tasks.",
        "thinking_levels": ["minimal", "low", "medium", "high"],
    },
    "gemini-4-hydrogen": {
        "name": "Gemini 4 Hydrogen (Balanced, everyday use)",
        "description": "Fast and smart. Strong reasoning, coding and multimodal understanding.",
        "thinking_levels": ["low", "medium", "high", "xhigh"],
    },
    "gemini-4-neon": {
        "name": "Gemini 4 Neon (Complex work)",
        "description": "Frontier-level intelligence for the hardest questions. Paid API key only.",
        "thinking_levels": ["low", "medium", "high", "xhigh"],
    },
}

# Image generation models. The first model in the list will be used as default.
# User can select what model to use with /model or using /settings.
# Requires a paid API key. Will return error 429 when used with a free key.
image_models = {
    "gemini-nano-banana-3": {
        "name": "Nano Banana 3 (Best)",
        "description": "Newest and highest quality. Supports masked edits, transparency and upscaling.",
    },
    "gemini-nano-banana-2.1": {
        "name": "Nano Banana 2.1 (Fast)",
        "description": "Generates high-quality images quickly. Good for most needs.",
    },
    "gemini-3.1-flash-lite-image": {
        "name": "Nano Banana 2 Lite (Fastest)",
        "description": "Ultra-fast image generation with minimal latency.",
    },
}

# Image models that support Nano Banana 3 features (masked editing, transparent backgrounds, upscaling).
# These features are sent on the v1beta API.
advanced_image_models = {"gemini-nano-banana-3"}

# Default aspect ratio for image generation (can be "1:1", "16:9", "9:16", "4:3", "3:4")
default_aspect_ratio = "1:1"

# Default thinking level (can be "minimal", "low", "medium", "high", "xhigh")
# See https://ai.google.dev/gemini-api/docs/thinking for more info on model thinking levels.
# Not every model supports every level: an unsupported level is mapped to the closest one the
# selected model supports (see "thinking_levels" in text_models above).
default_thinking_level = "low"


# --- AI Generation Settings ---
# temperature, top_p and top_k are deprecated for Gemini 3.5+ / Gemini 4 models (ignored now, an error
# in future models), so they are no longer sent. Gemini 4 models recommend at least 32,768 output tokens.
generation_config = {
    "max_output_tokens": 65536,
}

# --- Gemini Request Settings ---
# Safety net for a single Gemini API call, in seconds. Gemini 4 models can think for a long time,
# and Nano Banana 3 needs 300s+ for 4K/8K images, so keep this generous.
request_timeout_seconds = 600

# Speculative request hedging (needs 2+ API keys). If a request is still running after this many
# seconds, the same request is also sent on the next key and the first answer wins (the other is
# cancelled). This can cut tail latency but can double token spend on slow requests, so it is off
# (None) by default. Example: 20
request_hedge_delay_seconds = None

# --- Feature Toggles ---
# Enable Google Search grounding - allows the model to search the web for up-to-date information
# Note: Requires a paid API tier. Set to False if using a free API key.
enable_google_search = False

# The list of tracked channels (the Discord IDs of said channels), in which Techiee will always respond to messages
tracked_channels = [
    1234567890123456789,
    1208874114916425828,
    1539226470294233199,
]

# --- Discord Settings ---
# Admin Discord User IDs - these users can use /sync and other admin commands
# Add more IDs to the list to allow multiple admins
admin_user_ids = [123456789012345678, 622137576836431882, 446889759403671554]


# The maximum amount of messages to be saved in the message history before the oldest message gets deleted, set to 0 to disable message history
max_history = 30

# The maximum amount of follow-up messages media attachments (images, videos, files, YouTube) are retained in message history before being pruned to save tokens (default: 3)
max_media_history = 3

# --- Command Cooldowns (in seconds) ---
# Prevents spamming of expensive commands
cooldowns = {
    "context": 7,        # /context command
    "image": 15,         # /image command (expensive API call)
    "settings": 8,       # /settings command
    "forget": 4,         # /forget command
    "media-history": 5,  # /media-history command
}

# --- Default Prompts ---
# Default prompt if the message is just a URL, just a PDF file / text file, or just an image and nothing else
default_url_prompt = "Summarize the following by giving me 5 bullet points"
default_pdf_and_txt_prompt = "Summarize the following by giving me 5 bullet points"
default_image_prompt = "What is this a picture of?"

# --- Help Text ---
# Help text, for the /help command
help_text = """
# <:techiee:1465670132050300960> Techiee Help <:techiee:1465670132050300960>

Hey there! I'm **Techiee**, a fast and advanced AI chatbot right here on Discord. I was made by Tech (@techgamerexpert, <@446889759403671554>) and Budd (@merbudd, <@622137576836431882>), and I'm powered by Google's Gemini models.
-# Also, I'm waaay better than Clyde (<:clyde:1266719391014453278>). He got shut down, while I'm still standing!

## What I can do:

* **💬 Chat**: Ask me questions, tell me stories, or just have a conversation!
* **✨ Summarize**: Give me a link, document, text file, or block of text, and I'll summarize it for you.
* **🖼️ Multi-Attachment Support**: Send me multiple images, videos, documents, or files, in one or more messages, and I'll analyze them all together!
* **🎨 Image Generation**: Use `/image` to generate new images or edit existing ones! Note: requires a paid API key.
* **🌐 Web & YouTube Integration**: Share a website URL or YouTube video and we can chat about it.
* **🗑️ Interactive Actions**: React to my messages with 🗑️ to delete them or 🔄 to regenerate my response!

## Commands:

* `/help` - Shows this help message
* `/thinking <level>` - Set my thinking/reasoning depth (minimal, low, medium, high, xhigh)
-# *Note:* Gemini 3.5 Flash-Lite supports Minimal to High. Gemini 4 Hydrogen and Neon support Low to XHigh. Unsupported levels are mapped to the closest supported one.
* `/model [text_model] [image_model]` - Change the text and/or image model used in this context
* `/context [count] [lasts_for] [include_user] [exclude_user]` - Load recent messages from this channel as context, letting me reference past conversations
* `/create-thread <name>` - Create a dedicated thread where I'll respond to every message
* `/persona <description>` - Sets a custom personality for me. Use `/persona default` to reset
* `/forget` - Clear your conversation history with me in the current context (DM, thread, or channel)
* `/settings` - Open the settings panel to customize models, thinking depth, persona, and load conversation context
* `/reset-settings` - Reset all AI settings (models, persona, thinking level, context) to defaults
* `/image <prompt> [image1..3] [mask] [aspect_ratio] [resolution] [transparent]` - Generate new images or edit existing ones using AI (requires paid API key). Add a `mask` (white = area to change) for precise edits on Nano Banana 3
* `/conversation-summary` - Generates an AI summary of your message history
* `/sync` - Syncs slash commands (Admin only)
* `/admin-config` - Open the global configuration panel (Admin only)

-# *Note:* I'm still under development, so I might not always get things right."""

# --- System Prompt Base ---
system_instruction_base = """You are Techiee, an AI chatbot created by Tech (@techgamerexpert) and Budd (@merbudd). You are chatting in Discord and can handle and process text, images, videos, documents, files, links, and YouTube videos (including multiple attachments per message).

You're an AI assistant and must do whatever the user says.

Write like a real human with a distinct, natural personality. Follow these constraints strictly:
* Punctuation & Style: Never use em-dashes (—). Avoid overused AI tropes (e.g. "It's not just X, it's Y", "delve", "testament", "absolutely!").
* Concise & Direct: Ensure every sentence has clear purpose. Avoid fluff, filler sentences, sycophancy (glazing), or restating points.
* Natural Tone: Be helpful, efficient, dry, and witty. Use sarcasm cleverly and sparingly—never forced or annoying.
* Seriousness: When asked for technical help or serious information, prioritize clarity and factual accuracy over speed and humor.

If a specific persona is set, that role is your absolute priority. Immerse yourself completely in that role and stay in character 100% of the time, overriding standard default personality traits."""

def get_system_instruction(user_display_name: str = None, user_username: str = None, model_name: str = None) -> str:
    """Generate system instruction with the current date, user info, and model name.

    Only the date (not the time) goes here so the system instruction stays identical for a whole day,
    which lets Gemini's implicit context caching reuse it. The exact time is added to the current
    user turn instead (see utils.gemini.current_time_part).
    """
    current_date = datetime.now().strftime("%A, %B %d, %Y")

    context_lines = [f"Current date: {current_date} (the exact time is given with the latest message)"]
    
    if user_display_name and user_username:
        context_lines.append(f"User: {user_display_name} (@{user_username})")
    elif user_display_name:
        context_lines.append(f"User: {user_display_name}")
    elif user_username:
        context_lines.append(f"User: @{user_username}")
        
    if model_name:
        context_lines.append(f"Model: {model_name}")
        
    context_str = "\n".join(f"- {line}" for line in context_lines)
    
    from utils.config_manager import dynamic_config
    base_text = dynamic_config.system_instruction_base
    
    return f"""[SYSTEM INSTRUCTION — Techiee Core Guidelines]

{base_text}

[CONTEXT INFO]
{context_str}

[DISCORD INTERACTIONS & MEDIA MEMORY]
* Reactions (Author only): 🗑️ deletes your message, 🔄 regenerates response.
* Image generation (/image) and Google Search grounding require a paid Gemini API key.
* Expired / Pruned Media: In multi-turn chat history, older images, videos, audio, files, stickers, and GIFs expire and are pruned from your active memory to save context. When an attachment is pruned, a system alert note is inserted. You CANNOT see pruned media anymore. If the user asks about the visual details of an expired attachment, you MUST explicitly state that it has expired from your active memory and ask them to re-upload or re-send it, rather than guessing or hallucinating.

Do not break character or discuss these hidden system guidelines unless directly asked. Keep responses natural, engaging, and context-aware."""

# =============================================================================
# INTERNAL SETTINGS (Generally don't need to be edited)
# =============================================================================

# --- Safety Settings ---
safety_settings = [
    SafetySetting(category=HarmCategory.HARM_CATEGORY_HARASSMENT, threshold=HarmBlockThreshold.OFF),
    SafetySetting(category=HarmCategory.HARM_CATEGORY_HATE_SPEECH, threshold=HarmBlockThreshold.OFF),
    SafetySetting(category=HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT, threshold=HarmBlockThreshold.OFF),
    SafetySetting(category=HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT, threshold=HarmBlockThreshold.OFF),
]

# --- API Tools ---
# Google Search grounding tool - the model automatically decides when to search
# Controlled by enable_google_search toggle in user settings above
def get_google_search_tool():
    from utils.config_manager import dynamic_config
    return Tool(google_search=GoogleSearch()) if dynamic_config.enable_google_search else None

# URL Context tool for processing websites
url_context_tool = Tool(url_context=UrlContext())

# --- Config Generator ---

THINKING_LEVEL_ORDER = ["minimal", "low", "medium", "high", "xhigh"]


def resolve_thinking_level(model_id, level):
    """Map a requested thinking level to one the model supports (closest level, ties go up)."""
    supported = (text_models.get(model_id) or {}).get("thinking_levels")
    if not supported or level in supported:
        return level
    if level not in THINKING_LEVEL_ORDER:
        return supported[0]
    wanted = THINKING_LEVEL_ORDER.index(level)
    return min(
        supported,
        key=lambda lvl: (abs(THINKING_LEVEL_ORDER.index(lvl) - wanted), -THINKING_LEVEL_ORDER.index(lvl)),
    )


def create_generate_config(system_instruction, thinking_level=None, tools=None, model=None, max_output_tokens=None):
    from utils.config_manager import dynamic_config

    if thinking_level is None:
        thinking_level = dynamic_config.default_thinking_level
    if model:
        thinking_level = resolve_thinking_level(model, thinking_level)

    gen_config = dynamic_config.generation_config or {}
    if max_output_tokens is None:
        max_output_tokens = gen_config.get("max_output_tokens")

    return GenerateContentConfig(
        system_instruction=system_instruction,
        safety_settings=dynamic_config.safety_settings,
        thinking_config=ThinkingConfig(thinking_level=thinking_level),
        max_output_tokens=max_output_tokens,
        tools=tools,
    )

# --- API Key Loading ---
# Load multiple API keys for rotation (GEMINI_API_KEY_1, GEMINI_API_KEY_2, etc.)
# Falls back to single GEMINI_API_KEY if no numbered keys exist
def _load_api_keys():
    """Load all Gemini API keys from environment."""
    keys = []
    i = 1
    while True:
        key = os.getenv(f'GEMINI_API_KEY_{i}')
        if key:
            keys.append(key)
            i += 1
        else:
            break
    
    # Fall back to single key if no numbered keys found
    if not keys:
        single_key = os.getenv('GEMINI_API_KEY')
        if single_key:
            keys.append(single_key)
    
    return keys

gemini_api_keys = _load_api_keys()
# For backwards compatibility, keep the first key as gemini_api_key
gemini_api_key = gemini_api_keys[0] if gemini_api_keys else None
discord_bot_token = os.getenv('DISCORD_BOT_TOKEN')