"""
Gemini AI client and response generation functions using the native Google GenAI SDK.

All Gemini calls go through the SDK's native async client (`client.aio`), so requests run on the
event loop and can be cancelled cleanly (no worker threads).
"""
import asyncio
import io
import mimetypes
import time
from datetime import datetime

import aiohttp

from utils.helpers import convert_latex_to_discord

from google import genai
from google.genai.types import (
    Blob,
    Content,
    GenerateContentConfig,
    HttpOptions,
    ImageConfig,
    ImageMetadata,
    Part,
)

from config import (
    gemini_api_keys,
    get_system_instruction,
    get_google_search_tool,
    create_generate_config,
    url_context_tool,
)
from utils.config_manager import dynamic_config


# --- API Key Client Pool & Rotation Manager ---
class APIKeyManager:
    """Keeps one Gemini client per API key and rotates between them on rate limits/overloads.

    Clients are created once and reused, so rotating keys never rebuilds a client.
    """

    def __init__(self, api_keys, timeout_seconds=None):
        self.api_keys = list(api_keys or [])
        self.current_index = 0
        http_options = HttpOptions(timeout=int(timeout_seconds * 1000)) if timeout_seconds else None
        self._clients = [genai.Client(api_key=key, http_options=http_options) for key in self.api_keys]

        if self._clients:
            print(f"🔑 Client pool initialized with {len(self._clients)} key(s). Using key 1.")
        else:
            print("⚠️ Warning: No API keys found!")

    @property
    def client(self):
        """The client for the active key."""
        return self.client_at(self.current_index)

    def client_at(self, index):
        """The client for a key index (wraps around)."""
        if not self._clients:
            return None
        return self._clients[index % len(self._clients)]

    def index_of(self, client):
        """Key index of a pooled client (None if unknown)."""
        for index, pooled in enumerate(self._clients):
            if pooled is client:
                return index
        return None

    def rotate_key(self):
        """Rotate to the next API key. Returns True if rotated."""
        return self.rotate_from(self.current_index)

    def rotate_from(self, failed_index):
        """Move past a key that just failed.

        If another request already rotated away from `failed_index`, the active key is kept, so
        concurrent failures on the same key only rotate once. Returns True if a different key is
        now active.
        """
        if len(self.api_keys) <= 1:
            return False
        if self.current_index == failed_index:
            self.current_index = (failed_index + 1) % len(self.api_keys)
            print(f"🔄 Rotated to API key {self.current_index + 1} of {len(self.api_keys)}", flush=True)
        return True

    def get_current_key_info(self, index=None):
        """Human-readable key position, e.g. 'Key 2 of 3'."""
        if not self.api_keys:
            return "Key 0 of 0"
        idx = (self.current_index if index is None else index) % len(self.api_keys)
        return f"Key {idx + 1} of {len(self.api_keys)}"


# --- Initialize API Key Manager ---
api_key_manager = APIKeyManager(gemini_api_keys, timeout_seconds=dynamic_config.request_timeout_seconds)


# --- Error Classification ---

def _error_code(error):
    """HTTP status code from a google.genai APIError, if present."""
    code = getattr(error, "code", None)
    return code if isinstance(code, int) else None


def is_rate_limit_error(error):
    """Check if an exception is a 429 rate limit error."""
    if _error_code(error) == 429:
        return True
    error_str = str(error)
    return "429" in error_str and ("RESOURCE_EXHAUSTED" in error_str or "rate" in error_str.lower() or "quota" in error_str.lower())


def is_free_tier_error(error):
    """Check if a 429 error is specifically a free-tier limitation."""
    error_str = str(error).lower()
    if "429" not in error_str:
        return False
    free_tier_indicators = (
        "free tier", "free of charge", "billing", "paid tier",
        "paid api", "enable billing", "upgrade", "not available for", "not supported for",
    )
    return any(indicator in error_str for indicator in free_tier_indicators)


def is_server_overload_error(error):
    """Check if an exception is a 503 server overload or unavailable error."""
    if _error_code(error) == 503:
        return True
    error_str = str(error).upper()
    return "503" in error_str or "UNAVAILABLE" in error_str or "OVERLOADED" in error_str


def is_internal_server_error(error):
    """Check if an exception is a 500 INTERNAL error (the docs recommend retrying these)."""
    if _error_code(error) == 500:
        return True
    return "500 INTERNAL" in str(error).upper()


def is_transient_error(error):
    """Check if an exception is transient: 429 rate limit, 503 overload or 500 internal error."""
    return is_rate_limit_error(error) or is_server_overload_error(error) or is_internal_server_error(error)


# --- Request Execution (retries, key rotation, optional hedging) ---

_USE_CONFIG = object()


async def _run_with_optional_hedge(func, key_index, hedge_delay):
    """Run func(client) on one key; optionally race a duplicate on the next key if it is slow."""
    primary = asyncio.ensure_future(func(api_key_manager.client_at(key_index)))
    if not hedge_delay or len(api_key_manager.api_keys) < 2:
        return await primary

    done, _ = await asyncio.wait({primary}, timeout=hedge_delay)
    if primary in done:
        return primary.result()

    hedge_index = (key_index + 1) % len(api_key_manager.api_keys)
    print(f"⚡ Request still pending after {hedge_delay}s. Hedging on {api_key_manager.get_current_key_info(hedge_index)}...", flush=True)
    hedge = asyncio.ensure_future(func(api_key_manager.client_at(hedge_index)))
    pending = {primary, hedge}
    try:
        while pending:
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if task.exception() is None:
                    return task.result()
        # Both attempts failed: surface the primary's error.
        raise primary.exception()
    finally:
        for task in (primary, hedge):
            if not task.done():
                task.cancel()


async def execute_with_retry(func, hedge_delay=_USE_CONFIG, pin_key_index=None):
    """Run an async Gemini call with key rotation and retries on transient (429/503) errors.

    Args:
        func: `async def func(client)`; receives the Gemini client to use for this attempt.
        hedge_delay: seconds before a speculative duplicate request is fired on the next key.
            Defaults to `request_hedge_delay_seconds` from config (None disables hedging).
        pin_key_index: always use this key (no rotation, no hedging). Needed when the request
            references Files API uploads, which only the uploading key's project can read.
    """
    total_keys = len(api_key_manager.api_keys)
    if total_keys == 0:
        raise RuntimeError("No Gemini API key is configured. Set GEMINI_API_KEY_1 (or GEMINI_API_KEY) in your .env file.")
    if hedge_delay is _USE_CONFIG:
        hedge_delay = dynamic_config.request_hedge_delay_seconds
    if pin_key_index is not None:
        hedge_delay = None

    max_attempts = max(total_keys, 2)
    for attempt in range(1, max_attempts + 1):
        key_index = api_key_manager.current_index if pin_key_index is None else pin_key_index
        started = time.monotonic()
        try:
            result = await _run_with_optional_hedge(func, key_index, hedge_delay)
            print(f"⏱️ Gemini API call completed in {time.monotonic() - started:.2f}s ({api_key_manager.get_current_key_info(key_index)})", flush=True)
            return result
        except Exception as e:
            if not is_transient_error(e):
                raise
            print(f"⚠️ Transient error ({str(e)[:100]}) on {api_key_manager.get_current_key_info(key_index)}", flush=True)
            if attempt >= max_attempts:
                raise RuntimeError(f"API request failed after {attempt} attempt(s). Last error: {e}") from e
            if pin_key_index is None and api_key_manager.rotate_from(key_index):
                await asyncio.sleep(1)
            else:
                print(f"⏳ Retrying attempt {attempt + 1}/{max_attempts} after 2s backoff...", flush=True)
                await asyncio.sleep(2)


# --- Shared State ---
message_history = {}
tracked_threads = set()
context_settings = {}
pending_context = {}


def get_default_settings():
    """Fresh per-context settings built from the current (possibly admin-overridden) defaults."""
    return {
        "thinking_level": dynamic_config.default_thinking_level,
        "text_model": dynamic_config.default_text_model,
        "image_model": dynamic_config.default_image_model,
        "max_media_history": dynamic_config.max_media_history,
        "persona": None,
    }


# --- Context & Settings Helpers ---

def set_pending_context(context_key, contents, remaining_uses=1, listen_channel_id=None):
    pending_context[context_key] = {
        "contents": contents,
        "remaining_uses": remaining_uses,
        "listen_channel_id": listen_channel_id,
    }


def get_pending_context(context_key):
    return pending_context.get(context_key, {}).get("contents", [])


def decrement_pending_context(context_key):
    ctx = pending_context.get(context_key)
    if ctx:
        ctx["remaining_uses"] -= 1
        if ctx["remaining_uses"] <= 0:
            del pending_context[context_key]
            return 0
        return ctx["remaining_uses"]
    return 0


def has_pending_context(context_key):
    return context_key in pending_context


def get_pending_context_remaining(context_key):
    return pending_context.get(context_key, {}).get("remaining_uses", 0)


def get_pending_context_channel(context_key):
    return pending_context.get(context_key, {}).get("listen_channel_id")


def has_auto_respond_for_channel(user_id, channel_id):
    return any(
        len(key) >= 2 and key[1] == user_id and data.get("listen_channel_id") == channel_id
        for key, data in pending_context.items()
    )


def consume_pending_context(history_key, author_name=None):
    """Retrieve and decrement pending context for a history key if present."""
    pending_ctx = get_pending_context(history_key)
    if pending_ctx:
        remaining_before = get_pending_context_remaining(history_key)
        name_str = f" for {author_name}" if author_name else ""
        print(f"📚 Using pending context ({len(pending_ctx)} messages){name_str}, {remaining_before - 1} uses left after this", flush=True)
        decrement_pending_context(history_key)
    return pending_ctx or []


def get_history_key(message):
    """Get context key for message history based on channel/thread/DM type."""
    import discord
    if message.channel.id in tracked_threads:
        return ("thread", message.channel.id)
    if isinstance(message.channel, discord.DMChannel):
        return ("dm", message.author.id)
    if message.channel.id in dynamic_config.tracked_channels:
        return ("tracked", message.author.id)
    return ("mention", message.author.id)


# Alias: settings and history share the same key
get_settings_key = get_history_key


def get_interaction_context_key(interaction):
    """Get the appropriate context key and scope description from an interaction.

    Returns:
        tuple: (context_key, scope_msg, is_shared)
    """
    import discord
    channel_id = interaction.channel.id
    user_id = interaction.user.id
    user_mention = interaction.user.mention

    if channel_id in tracked_threads:
        return (("thread", channel_id), "this thread", True)
    if isinstance(interaction.channel, discord.DMChannel):
        return (("dm", user_id), "your DMs", False)
    if channel_id in dynamic_config.tracked_channels:
        return (("tracked", user_id), f"{user_mention} in this tracked channel", False)
    return (("mention", user_id), f"{user_mention} for @mentions", False)


def get_context_settings(settings_key):
    """Settings stored for a context key, or fresh defaults (not stored until changed)."""
    return context_settings.get(settings_key) or get_default_settings()


def get_settings(message):
    return get_context_settings(get_settings_key(message))


def set_settings_for_context(settings_key, settings):
    context_settings[settings_key] = settings


def get_model_display_name(model_id, models=None):
    """Display name for a model ID (falls back to the ID itself)."""
    models = dynamic_config.text_models if models is None else models
    info = models.get(model_id)
    return info["name"] if isinstance(info, dict) and info.get("name") else model_id


def get_effective_system_instruction(settings, user_display_name=None, user_username=None):
    text_model_id = settings.get("text_model") or dynamic_config.default_text_model
    model_name = get_model_display_name(text_model_id)
    base_instruction = get_system_instruction(user_display_name, user_username, model_name)
    if settings.get("persona"):
        return f"{settings['persona']}\n\n{base_instruction}"
    return base_instruction


# --- Media Handling ---

# Inline request data limits (Gemini file input methods): 100 MB, or 50 MB for PDFs.
# Bigger files go through the Files API.
INLINE_DATA_LIMIT = 100 * 1024 * 1024
INLINE_PDF_LIMIT = 50 * 1024 * 1024
# Text files are sent as plain text parts; cap them to stay well inside the context window.
MAX_TEXT_FILE_CHARS = 2_000_000
# Inline bytes allowed for one new turn; the rest of the request limit is left for history.
INLINE_REQUEST_BUDGET = 60 * 1024 * 1024


def _part_inline_size(part):
    inline = getattr(part, "inline_data", None)
    data = getattr(inline, "data", None) if inline is not None else None
    return len(data) if isinstance(data, (bytes, bytearray)) else 0
SUPPORTED_MEDIA_PREFIXES = ("image/", "video/", "audio/", "application/pdf")

_MIME_FIXUPS = {
    "image/apng": "image/png",
    "image/jpg": "image/jpeg",
    "audio/x-wav": "audio/wav",
    "video/quicktime": "video/mov",
}


def detect_mime_type(header_mime=None, filename_or_url=None, fallback="application/octet-stream"):
    """Best MIME type from a Content-Type header, then the file name/URL extension."""
    mime = (header_mime or "").split(";")[0].strip().lower()
    if not mime or mime in ("application/octet-stream", "binary/octet-stream"):
        guessed = None
        if filename_or_url:
            path = filename_or_url.split("?")[0].split("#")[0]
            guessed, _ = mimetypes.guess_type(path)
        mime = (guessed or fallback).lower()
    return _MIME_FIXUPS.get(mime, mime)


def is_supported_media_mime(mime_type):
    # SVG is XML text, not a raster image: media_to_parts sends it as text instead.
    return bool(mime_type) and mime_type.startswith(SUPPORTED_MEDIA_PREFIXES) and mime_type != "image/svg+xml"


def describe_mime(mime_type):
    """Short human description of a MIME type (used in prompts and prune notices)."""
    mime = (mime_type or "").lower()
    if "gif" in mime:
        return "GIF animation"
    if mime.startswith("video/"):
        return "video"
    if mime.startswith("image/"):
        return "image"
    if mime.startswith("audio/"):
        return "audio recording"
    if "pdf" in mime or mime.startswith("text/"):
        return "document"
    return "visual/media attachment"


def _decode_text(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _is_state(state, wanted):
    if not state:
        return False
    name = state if isinstance(state, str) else getattr(state, "name", str(state))
    return str(name).upper() == wanted


async def _wait_for_file_active(client, uploaded_file, max_wait_seconds=300, poll_interval=2):
    """Poll the Files API (on the same key that uploaded the file) until it is ACTIVE."""
    file_info = uploaded_file
    deadline = time.monotonic() + max_wait_seconds
    while not _is_state(getattr(file_info, "state", None), "ACTIVE"):
        if _is_state(getattr(file_info, "state", None), "FAILED"):
            raise RuntimeError(f"File processing failed: {uploaded_file.name}")
        if time.monotonic() >= deadline:
            raise RuntimeError(f"File processing timed out after {max_wait_seconds} seconds.")
        await asyncio.sleep(poll_interval)
        file_info = await client.aio.files.get(name=uploaded_file.name)
    return file_info


async def _upload_to_files_api(data, mime_type, display_name=None):
    """Upload large media to the Files API and wait until it can be used."""
    async def _upload(client):
        config = {"mime_type": mime_type}
        if display_name:
            config["display_name"] = display_name
        uploaded = await client.aio.files.upload(file=io.BytesIO(data), config=config)
        active = await _wait_for_file_active(client, uploaded)
        key_index = api_key_manager.index_of(client)
        if key_index is not None:
            if len(_file_key_owner) >= 5000:  # uploads expire after 48h; drop the oldest entries
                del _file_key_owner[next(iter(_file_key_owner))]
            _file_key_owner[active.uri] = key_index
        return active

    uploaded_file = await execute_with_retry(_upload, hedge_delay=None)
    return Part.from_uri(file_uri=uploaded_file.uri, mime_type=uploaded_file.mime_type or mime_type)


# Files API uploads are only readable by the key (project) that uploaded them: uri -> key index.
_file_key_owner = {}


def _uploader_key_for(contents):
    """Key index that must serve a request holding Files API parts (else None).

    Accepts one Content or a list. Uploads in earlier turns that are still in the request (media
    TTL) also only work on their uploader's key, so every turn is checked, newest first.
    """
    items = contents if isinstance(contents, list) else [contents]
    for content in reversed(items):
        for part in getattr(content, "parts", None) or []:
            file_data = getattr(part, "file_data", None)
            uri = getattr(file_data, "file_uri", None) if file_data else None
            if uri and uri in _file_key_owner:
                return _file_key_owner[uri]
    return None


async def media_to_parts(data, mime_type, filename=None, inline_budget=None):
    """Turn downloaded bytes into Gemini Parts.

    - Text files (any UTF-8 text) become a text Part.
    - Images, video, audio and PDFs are sent inline when small enough (the common case), which avoids
      Files API round-trips and keeps history valid across API key rotation.
    - Larger media is uploaded to the Files API.

    inline_budget: bytes still available for inline data in this request (the API limit covers the
    whole request, not each file); media that doesn't fit is uploaded instead.

    Returns an empty list when the data can't be sent to Gemini.
    """
    if not data:
        return []
    mime_type = detect_mime_type(mime_type, filename)

    if not is_supported_media_mime(mime_type):
        text = _decode_text(data)
        if text is None:
            print(f"⚠️ Unsupported attachment type for Gemini: {mime_type} ({filename or 'unnamed'})", flush=True)
            return []
        if len(text) > MAX_TEXT_FILE_CHARS:
            text = text[:MAX_TEXT_FILE_CHARS] + "\n... [truncated]"
        header = f"[File: {filename}]" if filename else "[File]"
        return [Part(text=f"{header}\n{text}")]

    limit = INLINE_PDF_LIMIT if mime_type == "application/pdf" else INLINE_DATA_LIMIT
    if inline_budget is not None:
        limit = min(limit, inline_budget)
    if len(data) <= limit:
        return [Part.from_bytes(data=data, mime_type=mime_type)]

    try:
        return [await _upload_to_files_api(data, mime_type, filename)]
    except Exception as e:
        print(f"⚠️ Failed to upload {filename or mime_type} to the Gemini Files API: {e}", flush=True)
        return []


MAX_DOWNLOAD_BYTES = 2 * 1024 * 1024 * 1024  # Files API per-file limit (2 GB)
# Decorative media (GIF embeds, emojis, image links, reply-chain images) must not stall a reply.
EXTRA_MEDIA_MAX_BYTES = 25 * 1024 * 1024
EXTRA_MEDIA_TIMEOUT = aiohttp.ClientTimeout(total=30)


async def download_bytes(session, url, headers=None, max_bytes=MAX_DOWNLOAD_BYTES, timeout=None):
    """Download a URL. Returns (bytes, content_type) or (None, None) on failure or if over max_bytes."""
    if headers is None:
        from utils.helpers import DEFAULT_HTTP_HEADERS
        headers = DEFAULT_HTTP_HEADERS
    try:
        get_kwargs = {"headers": headers}
        if timeout is not None:
            get_kwargs["timeout"] = timeout
        async with session.get(url, **get_kwargs) as resp:
            if resp.status != 200:
                print(f"⚠️ Download failed ({resp.status}) for {url}", flush=True)
                return None, None
            declared = resp.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                print(f"⚠️ Skipping {url}: {int(declared)} bytes is over the {max_bytes} byte limit", flush=True)
                return None, None
            content = getattr(resp, "content", None)
            if not declared and type(content).__name__ == "StreamReader":
                # No declared size: stream with a cap instead of trusting the server.
                chunks, total = [], 0
                async for chunk in content.iter_chunked(1 << 20):
                    total += len(chunk)
                    if total > max_bytes:
                        print(f"⚠️ Skipping {url}: over the {max_bytes} byte limit", flush=True)
                        return None, None
                    chunks.append(chunk)
                return b"".join(chunks), resp.headers.get("Content-Type", "")
            return await resp.read(), resp.headers.get("Content-Type", "")
    except Exception as e:
        print(f"⚠️ Download error for {url}: {e}", flush=True)
        return None, None


async def download_attachment(attachment, session, **download_kwargs):
    """Download a Discord attachment. Returns (bytes, mime_type) or (None, None)."""
    data, header_mime = await download_bytes(session, attachment.url, **download_kwargs)
    if data is None:
        return None, None
    return data, detect_mime_type(attachment.content_type or header_mime, attachment.filename)


async def attachment_to_parts(attachment, session, inline_budget=None, **download_kwargs):
    """Download a Discord attachment and convert it to Gemini Parts."""
    data, mime_type = await download_attachment(attachment, session, **download_kwargs)
    if data is None:
        return []
    return await media_to_parts(data, mime_type, attachment.filename, inline_budget)


# --- Message History ---

def update_message_history(message, content):
    if content is None:
        return
    history_key = get_history_key(message)
    history = message_history.setdefault(history_key, [])
    history.append(content)
    overflow = len(history) - dynamic_config.max_history
    if overflow > 0:
        del history[:overflow]
    if getattr(content, "role", None) == "user" and _contains_media(history):
        # Drop expired media from stored history too, so old inline bytes don't stay in memory.
        history[:] = prune_media_parts_by_ttl(history, settings=get_settings(message))


def _part_mime(part):
    file_data = getattr(part, "file_data", None)
    if file_data:
        return getattr(file_data, "mime_type", "") or ""
    inline_data = getattr(part, "inline_data", None)
    if inline_data:
        if isinstance(inline_data, dict):
            return inline_data.get("mime_type", "") or ""
        return getattr(inline_data, "mime_type", "") or ""
    return ""


def is_media_part(part):
    """Check if a Part contains heavy media (file_data, inline_data, file_uri)."""
    if not part:
        return False
    return bool(
        getattr(part, "file_data", None)
        or getattr(part, "inline_data", None)
        or getattr(part, "file_uri", None)
    )


def _contains_media(contents):
    return any(is_media_part(part) for item in contents for part in (getattr(item, "parts", None) or []))


def prune_media_parts_by_ttl(contents, max_media_turns=None, settings=None):
    """
    Remove heavy media parts (images, videos, files, audio, YouTube) from user turns older than
    max_media_turns (default 3 user turns ago) and insert a notice so the model knows the
    attachment expired instead of guessing.
    """
    if not contents:
        return []

    if not isinstance(max_media_turns, int):
        if settings and isinstance(settings.get("max_media_history"), int):
            max_media_turns = settings["max_media_history"]
        else:
            val = getattr(dynamic_config, "max_media_history", 3)
            max_media_turns = val if isinstance(val, int) else 3

    if max_media_turns < 0:
        return contents

    user_indices = [i for i, item in enumerate(contents) if getattr(item, "role", "user") == "user"]

    # The last user index is the current turn (0 turns ago); the previous one is 1 turn ago, etc.
    keep = max(max_media_turns, 1)
    prune_indices = set(user_indices[:-keep]) if len(user_indices) > keep else set()
    if not prune_indices:
        return contents

    sanitized_contents = []
    for idx, item in enumerate(contents):
        parts = getattr(item, "parts", None)
        if idx not in prune_indices or not parts:
            sanitized_contents.append(item)
            continue

        new_parts = []
        media_descs = []
        for part in parts:
            if is_media_part(part):
                media_descs.append(describe_mime(_part_mime(part)))
            else:
                new_parts.append(part)

        if media_descs:
            desc_str = ", ".join(dict.fromkeys(media_descs))
            prune_notice = f"[SYSTEM ALERT: The {desc_str} originally sent with this message has expired and been pruned from your active memory to optimize context tokens. You CANNOT see or inspect this {desc_str} anymore. If the user asks about what is shown or happening in this {desc_str}, you MUST explicitly state that it has expired from your active memory and ask them to re-upload or re-send it rather than guessing or hallucinating.]"
            first_text = getattr(new_parts[0], "text", None) if new_parts else None
            if first_text is not None:
                new_parts[0] = Part(text=f"{prune_notice}\n\n{first_text}")
            else:
                new_parts.insert(0, Part(text=prune_notice))
        elif not new_parts:
            new_parts = [Part(text="[Message content empty]")]

        sanitized_contents.append(Content(role=getattr(item, "role", "user"), parts=new_parts))

    return sanitized_contents


def get_message_history_contents(message):
    """Stored history for this message's context (media TTL is applied per request)."""
    return list(message_history.get(get_history_key(message), []))


def create_user_content(parts):
    return Content(role="user", parts=parts)


def create_model_content(text):
    if text is None:
        return None
    return Content(role="model", parts=[Part(text=text)])


# --- Core Gemini API Call Helper ---

def _normalize_contents(contents):
    """Ensure contents is a list of Content objects."""
    if not contents:
        return []
    items = contents if isinstance(contents, list) else [contents]
    normalized = []
    for item in items:
        if isinstance(item, str):
            normalized.append(Content(role="user", parts=[Part(text=item)]))
        elif isinstance(item, Part):
            normalized.append(Content(role="user", parts=[item]))
        else:
            normalized.append(item)
    return normalized


def current_time_part():
    return Part(text=f"[Current time: {datetime.now().strftime('%A, %B %d, %Y at %I:%M %p')}]")


def _with_current_time(contents):
    """Attach the current time to the latest user turn (without mutating stored history)."""
    if not contents or getattr(contents[-1], "role", "user") != "user":
        return contents
    last = contents[-1]
    return contents[:-1] + [Content(role="user", parts=list(getattr(last, "parts", None) or []) + [current_time_part()])]


def _response_parts(response):
    try:
        candidates = getattr(response, "candidates", None)
        if candidates:
            content = getattr(candidates[0], "content", None)
            parts = getattr(content, "parts", None) if content else None
            if isinstance(parts, list):
                return parts
    except Exception:
        pass
    return []


def extract_response_text(response):
    """Extract the answer text from a GenerateContentResponse, skipping thought parts."""
    if not response:
        return None
    try:
        text = getattr(response, "text", None)
        if isinstance(text, str) and text:
            return text
    except Exception:
        pass

    text_parts = [
        part.text for part in _response_parts(response)
        if not getattr(part, "thought", False) and isinstance(getattr(part, "text", None), str) and part.text
    ]
    return "".join(text_parts) if text_parts else None


def _enum_name(value):
    if isinstance(value, str):
        return value
    name = getattr(value, "name", None)
    return name if isinstance(name, str) else None


def _empty_response_message(response):
    """Explain why a response came back without text."""
    feedback = getattr(response, "prompt_feedback", None)
    block_reason = _enum_name(getattr(feedback, "block_reason", None)) if feedback else None
    if block_reason and block_reason != "BLOCK_REASON_UNSPECIFIED":
        return f"❌ My response was blocked ({block_reason}). Try rephrasing your message."

    candidates = getattr(response, "candidates", None)
    finish_reason = None
    if isinstance(candidates, list) and candidates:
        finish_reason = _enum_name(getattr(candidates[0], "finish_reason", None))
    if finish_reason == "MAX_TOKENS":
        return "❌ I ran out of output tokens before I could answer. Try a lower thinking level or a shorter request."
    if finish_reason and finish_reason not in ("STOP", "FINISH_REASON_UNSPECIFIED"):
        return f"❌ I couldn't generate a response (finish reason: {finish_reason}). Please try again."
    return "❌ I received an empty response. Please try again."


def _strip_expired_file_parts(contents):
    """Replace older Files API references and invalid inline data with a placeholder."""
    if not contents:
        return []
    sanitized = []
    total = len(contents)
    for idx, item in enumerate(contents):
        is_current_turn = (idx == total - 1)
        parts = getattr(item, "parts", None)
        if not parts:
            continue
        new_parts = []
        for part in parts:
            file_data = getattr(part, "file_data", None)
            has_file_uri = bool(file_data and getattr(file_data, "file_uri", None))
            inline_data = getattr(part, "inline_data", None)
            mime_type = _part_mime(part) if inline_data else ""
            is_invalid_inline = bool(inline_data and not is_supported_media_mime(mime_type))

            if (not is_current_turn and has_file_uri) or is_invalid_inline:
                new_parts.append(Part(text="[Attachment media expired or unavailable]"))
            else:
                new_parts.append(part)

        sanitized.append(Content(role=getattr(item, "role", "user"), parts=new_parts or [Part(text="[Attachment media expired or unavailable]")]))
    return sanitized


_BAD_MEDIA_HINTS = ("404", "403", "not found", "permission", "expired", "invalid argument", "file_data", "unsupported")


async def _generate_response(contents, settings, user_display_name=None, user_username=None, tools=None):
    """Central helper for calling Gemini models.generate_content."""
    model = settings.get("text_model") or dynamic_config.default_text_model
    config = create_generate_config(
        system_instruction=get_effective_system_instruction(settings, user_display_name, user_username),
        thinking_level=settings.get("thinking_level") or dynamic_config.default_thinking_level,
        tools=tools,
        model=model,
    )

    full_contents = prune_media_parts_by_ttl(_normalize_contents(contents), settings=settings)
    full_contents = _with_current_time(full_contents)
    pinned_key = _uploader_key_for(full_contents) if full_contents else None

    async def _call(request_contents):
        return await execute_with_retry(
            lambda client: client.aio.models.generate_content(model=model, contents=request_contents, config=config),
            pin_key_index=pinned_key,
        )

    try:
        response = await _call(full_contents)
    except Exception as exc:
        err_msg = str(exc).lower()
        # Old Files API references expire after 48h (or belong to another API key's project).
        # Only worth a second call if the request actually carries media.
        if _contains_media(full_contents) and any(hint in err_msg for hint in _BAD_MEDIA_HINTS):
            print("⚠️ Media in history may have expired or be invalid. Retrying with sanitized history...", flush=True)
            response = await _call(_strip_expired_file_parts(full_contents))
        else:
            raise

    extracted_text = extract_response_text(response)
    if not extracted_text:
        return _empty_response_message(response)

    return convert_latex_to_discord(extracted_text)


def text_tools():
    """Tools for chat turns: native URL context (Gemini reads any link in the conversation itself),
    plus Google Search grounding when enabled."""
    search_tool = get_google_search_tool()
    return [url_context_tool] + ([search_tool] if search_tool else [])


def url_tools():
    """Tools for website turns (the same native URL context + optional search as chat turns)."""
    return text_tools()


# --- Public Response Generation Functions ---

async def generate_response_with_text(contents, settings, user_display_name=None, user_username=None, tools=_USE_CONFIG):
    """Generate a response for a full contents list. Errors come back as "❌ ..." text, never raised.

    tools defaults to the normal chat tools (Google Search grounding when enabled).
    """
    try:
        if tools is _USE_CONFIG:
            tools = text_tools()
        return await _generate_response(contents, settings, user_display_name, user_username, tools=tools)
    except Exception as e:
        return f"❌ Exception: {str(e)}"


async def respond_to_user_parts(user_parts, settings, history=None, user_display_name=None, user_username=None, tools=None):
    """Send history + one new user turn to Gemini (same error handling as generate_response_with_text)."""
    contents = list(history or []) + [Content(role="user", parts=user_parts)]
    return await generate_response_with_text(contents, settings, user_display_name, user_username, tools=tools)


def _default_attachment_prompt(mime_types):
    kinds = {describe_mime(m) for m in mime_types}
    kinds = {"image" if k == "GIF animation" else k for k in kinds}
    if kinds == {"image"}:
        return dynamic_config.default_image_prompt
    if kinds <= {"video", "audio recording"}:
        return "What are these videos or recordings about? Summarize them for me."
    if kinds == {"document"}:
        return dynamic_config.default_pdf_and_txt_prompt
    return "Please analyze the attached media and documents."


async def prepare_attachment_parts(attachments, user_text, extra_parts=None):
    """Download Discord attachments (concurrently) and build the user turn's Parts.

    Args:
        extra_parts: additional Parts from the same message (GIF/emoji/image-link media).

    Returns:
        The list of Parts, or None if no attachment could be read.
    """
    if not attachments:
        return None
    async with aiohttp.ClientSession() as session:
        downloads = await asyncio.gather(*(download_attachment(att, session) for att in attachments))

    # The inline limit covers the whole request, so share one budget across the attachments (keeping
    # room for history and other media); whatever doesn't fit goes through the Files API.
    # Sizes are known up front, so decide inline-vs-upload first, then convert (and upload) in parallel.
    budget = INLINE_REQUEST_BUDGET - sum(_part_inline_size(p) for p in extra_parts or [])
    budgets = []
    for data, _ in downloads:
        budgets.append(max(budget, 0))
        if data is not None and len(data) <= budget:
            budget -= len(data)
    results = await asyncio.gather(*(
        media_to_parts(data, mime_type, att.filename, inline_budget=att_budget)
        for att, (data, mime_type), att_budget in zip(attachments, downloads, budgets)
        if data is not None
    ))
    readable = [(att, mime_type) for att, (data, mime_type) in zip(attachments, downloads) if data is not None]

    media_parts = []
    filenames = []
    mime_types = []
    for (att, mime_type), parts in zip(readable, results):
        if parts:
            media_parts.extend(parts)
            filenames.append(att.filename)
            mime_types.append(mime_type)

    if not media_parts:
        return None

    prompt = user_text or _default_attachment_prompt(mime_types)
    return [Part(text=f"[Attachments: {', '.join(filenames)}]\n{prompt}")] + media_parts + list(extra_parts or [])


def youtube_user_parts(url, user_text):
    """User turn for a YouTube link (Gemini reads public YouTube videos natively)."""
    prompt = user_text.replace(url, "").strip() if user_text else ""
    return [Part.from_uri(file_uri=url, mime_type="video/*"), Part(text=prompt or dynamic_config.default_url_prompt)]


def website_user_parts(url, user_text):
    """User turn for a web page: the URL stays in the prompt so the URL context tool fetches it."""
    if not user_text:
        prompt = f"{dynamic_config.default_url_prompt} {url}"
    elif url not in user_text:
        prompt = f"{user_text} {url}"
    else:
        prompt = user_text
    return [Part(text=prompt)]


# --- Image Generation & Editing ---

def is_advanced_image_model(model_id):
    return model_id in (dynamic_config.advanced_image_models or ())


async def generate_or_edit_image(prompt, images=None, aspect_ratio=None, image_model=None, mask=None, image_size=None, transparent=False):
    """Generate or edit images with Nano Banana models.

    Args:
        prompt: What to generate, or how to edit the input image(s).
        images: list of (bytes, mime_type) input images (optional).
        aspect_ratio: e.g. "16:9". Only defaults to the configured ratio for new images, so edits
            keep the input image's shape.
        image_model: model ID (defaults to the configured image model).
        mask: (bytes, mime_type) PNG mask for a masked edit of images[0]. White pixels are edited,
            black pixels stay untouched. Nano Banana 3 only.
        image_size: "1K", "2K" or "4K".
        transparent: request a transparent PNG background. Nano Banana 3 only.

    Returns:
        (text_response, generated_images) where generated_images is a list of (bytes, mime_type).
    """
    model = image_model or dynamic_config.default_image_model
    try:
        parts = []
        for index, (img_bytes, mime_type) in enumerate(images or []):
            image_metadata = ImageMetadata(reference_type="BASE_IMAGE") if (mask and index == 0) else None
            parts.append(Part(inline_data=Blob(data=img_bytes, mime_type=mime_type), image_metadata=image_metadata))
        if mask:
            mask_bytes, mask_mime = mask
            parts.append(Part(inline_data=Blob(data=mask_bytes, mime_type=mask_mime), image_metadata=ImageMetadata(reference_type="MASK")))
        parts.append(Part(text=prompt))

        image_config = {}
        effective_ratio = aspect_ratio or (None if images else dynamic_config.default_aspect_ratio)
        if effective_ratio:
            image_config["aspect_ratio"] = effective_ratio
        if image_size:
            image_config["image_size"] = image_size
        if transparent:
            image_config["background"] = "TRANSPARENT"
            image_config["output_mime_type"] = "image/png"

        config_kwargs = {
            "response_modalities": ["TEXT", "IMAGE"],
            "safety_settings": dynamic_config.safety_settings,
        }
        if image_config:
            config_kwargs["image_config"] = ImageConfig(**image_config)
        if mask or transparent:
            # Masked edits and transparent backgrounds are v1beta-only Nano Banana 3 fields.
            timeout = dynamic_config.request_timeout_seconds
            config_kwargs["http_options"] = HttpOptions(
                api_version="v1beta",
                timeout=int(timeout * 1000) if timeout else None,
            )
        config = GenerateContentConfig(**config_kwargs)
        contents = [Content(role="user", parts=parts)]

        try:
            response = await execute_with_retry(
                lambda client: client.aio.models.generate_content(model=model, contents=contents, config=config),
                hedge_delay=None,  # image calls are expensive; never duplicate them
            )
        except Exception as e:
            if is_free_tier_error(e):
                return ("❌ Image generation requires a **paid Gemini API key**.", [])
            raise

        texts = []
        generated_images = []
        for part in _response_parts(response):
            if getattr(part, "thought", False):
                continue  # thinking models also return draft "thought" images and text
            inline_data = getattr(part, "inline_data", None)
            if inline_data is not None and getattr(inline_data, "data", None):
                generated_images.append((inline_data.data, inline_data.mime_type or "image/png"))
            elif isinstance(getattr(part, "text", None), str) and part.text.strip():
                texts.append(part.text)

        text_response = convert_latex_to_discord("\n".join(texts)) if texts else None
        if not generated_images and not text_response:
            text_response = _empty_response_message(response)
        return (text_response, generated_images)
    except Exception as e:
        return (f"❌ Exception: {str(e)}", [])
