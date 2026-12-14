# Changelog

## [3.0.0] - 2026-12-13

### 🚀 Highlights
* **Gemini 4 models**: The default lineup is now `gemini-3.5-flash-lite` (fast, low latency), `gemini-4-hydrogen` (balanced, everyday use) and `gemini-4-neon` (complex work, paid key only), with Nano Banana 3 (`gemini-nano-banana-3`) as the default image model. Nano Banana 2.1 (`gemini-nano-banana-2.1`) and 2 Lite (`gemini-3.1-flash-lite-image`) remain as faster image options.
* **Better image editing**: `/image` supports masked edits (a PNG mask that marks what to change), transparent backgrounds, 1K/2K/4K output and multiple output images.
* **Native Gemini features instead of custom code**: Gemini now reads websites itself through the URL context tool (replacing the custom HTML scraper), and media is sent inline up to the current API limits instead of always going through the Files API.
* **Faster and leaner**: One shared pipeline handles every message type; reply chains, GIFs, emojis and image links download in parallel; retries and regenerations never re-download attachments; and implicit prompt caching now works.
* **Up-to-date SDK**: Requires `google-genai` 3.9+ and uses the SDK's native async client with one pooled client per API key.

---

### ✨ Added

#### 🤖 AI Core & Model Management
* **`xhigh` thinking level** in `/thinking` and `/settings` for Gemini 4 models.
* **Per-model thinking levels**: Each model has a list of supported levels, and a requested level is mapped to the closest one the model supports (for example `minimal` becomes `low` on Gemini 4, and `xhigh` becomes `high` on Flash-Lite), so switching models never causes API errors.
* **Clear empty-response messages**: When Gemini returns no text, the bot says why (blocked by safety filters, hit the output limit, or another finish reason).
* **Optional request hedging** (`request_hedge_delay_seconds`, off by default): if enabled, a slow request is raced against a second request on the next API key and the loser is cancelled.
* **Request timeout setting** (`request_timeout_seconds`, default 600s).

#### 🛠️ Commands & Administration
* **`/image` options**: `mask`, `resolution` (1K, 2K, 4K), `transparent`, and 3:2, 2:3 and 4:5 aspect ratios. Masks and transparency require Nano Banana 3, and the command explains this when another model is selected.
* **Regenerate expiry message**: Reacting 🔄 on a reply that is too old to regenerate now explains why instead of doing nothing.

#### 🖼️ Multimodal & Media Processing
* **Text files as text**: Code, logs and other text files are sent to Gemini as text instead of being uploaded.
* **Mixed attachments in one request**: Images, videos, audio, PDFs and text files in a single message are processed together, along with any GIFs, emojis or image links in the same message.
* **Smart MIME detection** from Discord's content type, the server's header and the file extension.
* **Sticker images**: PNG, APNG and GIF stickers are now sent to Gemini as images (Lottie stickers stay text labels).
* **Links in normal chat**: The native URL context tool is now on for every chat turn, so Gemini can read links in replies, attachments and YouTube messages too.

#### 🧪 Testing & CI/CD
* **Automated test suite** (`tests/`) for configuration, Gemini utilities, key rotation and message processing, plus a GitHub Actions release workflow (`.github/workflows/release.yml`).
* Expanded the test suite to 78 tests covering media handling, the inline size budget, Files API key pinning, image requests (masks, transparency, multiple outputs), per-model thinking levels, LaTeX currency handling and regenerate expiry.

---

### 🔄 Changed & Refactored
* **Unified processors**: The separate image, video and file processors are merged into one `AttachmentProcessor`, and every processor uses one shared `respond_and_send` flow in `cogs/processors/base.py`.
* **Inline media first**: Attachments up to 100 MB (50 MB for PDFs) are sent inline, sharing one size budget per message; only larger files go through the Files API, in parallel. Requests that use uploaded files stay on the API key that uploaded them.
* **Time in the latest message**: The exact current time is now attached to the newest message instead of the system prompt, so Gemini's implicit caching can reuse the rest of the prompt.
* **Removed deprecated sampling settings**: `temperature` and `top_p` are no longer sent (Gemini now ignores them and will reject them in future). The output cap was raised to 65,536 tokens, and `/admin-config` no longer shows those two fields.
* **Standard emojis are read from text**: The bot no longer downloads an image for every Unicode emoji, since Gemini understands them natively.
* **Reply chains use Discord's cache** where possible instead of fetching every parent message.
* **Stored history drops expired media**, so old images and videos don't stay in memory.
* **Regenerate memory limit**: 🔄 regenerate now works for the 100 most recent replies from the last hour (🗑️ delete still works for the last 1,000), which stops old images from piling up in memory.
* **Removed leftover Interactions API plumbing** (`interaction_history`) from the earlier migration that was reverted.
* **Dependency minimums** in `requirements.txt`: `google-genai>=3.9.0`, `discord.py>=2.7.1`, `aiohttp>=3.14`.
* **Keep-alive web server** now runs as a daemon thread, so it no longer keeps the process running after the bot stops.
* **Low media resolution for decorative images**: Custom emojis and stickers use Gemini's per-part low media resolution, which cuts their token cost.
* **Leaner gateway connection**: The bot now requests only the intents it uses (default, message content and members) instead of every intent, so it no longer receives presence events it never used.
* **500 INTERNAL errors are retried** (with key rotation) like 429 and 503 errors.
* **No-polling typing indicator**: The typing session waits on an event instead of checking every 0.3s, and uses discord.py's public typing API.

---

### 🐛 Fixed
* **System prompt model name**: The system prompt showed the model's raw config data instead of its name.
* **Attachments dropped other media**: Messages with attachments ignored GIFs, emojis and image links in the same message.
* **`/create-thread` crash**: New threads were added to a set using a list method.
* **Stale default settings**: Settings now always start from the current (admin-overridden) defaults.
* **Image edits forced to 1:1**: Edits now keep the input image's shape unless an aspect ratio is chosen.
* **Only the last generated image was sent**, and draft "thought" images could be returned. All final images are now sent.
* **Currency in LaTeX conversion**: Text like "$5 and $10" is no longer turned into inline math.
* **Failed regenerations replaced good answers**: If regenerating fails, the original reply and history are kept.
* **One broken reply chain or embed dropped the whole message**: The bot now answers without the failed extras.
* **Website links with a preview image skipped the website**: They are now read with URL context.
* **SVG files sent as images**: SVGs are now sent as text, since Gemini doesn't accept them as images.
* **No size limit on downloads**: Linked media is capped (25 MB and 30s for GIFs, emojis and links), and attachments are capped at the Files API limit.
* **🗑️/🔄 changed the wrong reply in history**: Deleting or regenerating an older reply removed the newest stored answer instead, and deleting an error reply removed a real answer. Reactions now change exactly the reply they were used on.
* **File names treated as websites**: Messages like "check config.py" were sent through the website flow. Links now need `http(s)://` or `www.`, and trailing punctuation or `<...>` wrapping is no longer kept in the URL.
* **Split code blocks lost formatting**: Code blocks longer than one Discord message are now closed and reopened (with their language) across the split messages.
* **Files API uploads in earlier turns** could hit a different API key and fail; requests now stay on the uploading key for any upload still in the request.
* **Background tasks could be garbage-collected** mid-run (message handling, retry countdowns, typing stops); they are now kept alive until they finish.
* **Error handler** could fail to answer cooldown and permission errors on already-deferred commands, and now logs tracebacks for unexpected errors.
* **`/conversation-summary`** no longer sends web tools with the request, and shows errors as plain messages instead of as a summary.
* **Admin config** is written atomically (no corrupt `admin_config.json` after a crash), and negative history limits are rejected.

---

## [2.10.0-exp] - 2026-03-14

### Added
- **Gemini 3.1 Flash-Lite Support**: Integrated the new `gemini-3.1-flash-lite` as the default model for faster and more efficient responses.
- **Model Lists**: Turned the text and image model configs in `config.py` into a list of models that can be used. The first model in the list is the default model.
- **Model Switching Interface**: Added a dedicated `/model` slash command to swap between text and image models (Gemini 3 Flash, 3.1 Flash-Lite, 3.1 Pro, Nano Banana 2/Pro).
- **Settings UI Expansion**: Updated the `/settings` panel with interactive dropdowns for live text and image model selection.

### Changed
- **Thinking Default Update**: Increased the default thinking level to **Low** (formerly Minimal).
- **Configuration Architecture**: Refactored `config.py` to use dictionary-based model lists, removing hardcoded model strings in favor of dynamic fallback to the first listed item.
- **Dynamic Model Name in System Prompt**: The system prompt now dynamically includes the current model name.

---


## [2.9.1-exp] - 2026-02-23 (Experimental)

### Fixed

- **Command Stability**: Resolved a `NameError` in the `/image` command (`safety_settings` undefined) and an error in the `/settings` panel (`max_history` undefined).
- **Mention Perception**: Removed the restrictive regex in `clean_discord_message` that stripped Discord mentions. The bot now correctly "sees" raw user, channel, and role mentions in its message context for better conversational awareness.
- **Dynamic Config Consistency**: Standardized all command cooldowns and history checks (across 11+ files) to use the `dynamic_config` system, ensuring global changes via `/admin-config` apply instantly to all bot operations.

---

## [2.9.0-exp] - 2026-02-22 (Experimental)

### Added

- **Dynamic Configuration System**: Introduced a new dynamic settings layer managed by `ConfigManager`. The bot now reads from `admin_config.json` for persistent overrides, allowing configuration changes without restarting.
- **`/admin-config` Command**: A new interactive, admin-only command using Discord Views and Modals to globally configure models, AI parameters (temperature, tokens), system prompts, and toggle features like Google Search.
- **Privacy-Aware Logging**: Implemented context-aware logging via `log_new_message` which automatically obscures the contents of DM messages from terminal logs while showing message origins (DM, thread, tracked channel, or mention).
- **Improved Multimodal Persistence**: Fixed bugs where stickers, custom emojis, and GIFs were not correctly preserved in message history and `/context`. GIFs are now uploaded via the Files API for full temporal processing.

### Changed

- **Renamed Discord User ID config**: `discord_user_id` and `discord_admin_ids` is now `admin_user_ids`.
- **Operational Stability**: Improved `on_disconnect` handling in `Techiee.py` to prevent unnecessary typing indicator resets during minor network drops.

---

## [2.8.1] - 2026-02-22

### Added

- **Docs and prompt polish**: Updated README, SETUP, and help text to describe multi attachment support, reply chain context, context tools, and the newer commands like `/settings`, `/reset-settings`, and `/conversation-summary`. Extended the system prompt with clearer SYSTEM INFO blocks and thinking level notes for Flash vs Pro.
- **Operational safety**: Added a global exception catcher in the router to surface silent crashes, plus extra Gemini timing logs and context about reply chain behavior.

### Changed

- **Typing and cooldown tuning**: Fixed typing refcounts and GIF proxy parsing, improved keep alive behavior in `TypingManager`, and refined cooldown settings to better protect expensive operations like `/image` and context loading.
- **History, retry, and reactions**: Ensured delete and regenerate via reactions propagate history changes using `history_key`, wired retry flow into the reaction tracker, and kept regenerated responses fully aligned with `message_history` and reaction controls.

---

## [2.8.0-exp] - 2026-02-10 (Experimental)

### Added

- **Emoji, sticker, GIF and embed context**: Techiee now sees custom emojis, stickers, GIFs from Tenor or Giphy, and rich embeds (titles, descriptions, fields, footers) as real context instead of opaque links.
- **Image API handling**: Improved `/image` error handling to recognize free tier Gemini API rate limits and return a clear “paid key required” style message.

### Changed

- **Typing system**: Rewrote typing handling around `TypingManager` and `channel.typing()` so typing stays active for concurrent work, then stops immediately once the final chunk is sent.
- **Settings context parity**: Brought the `/settings` context UI to parity with `/context`, including attachment handling, auto respond behavior in non tracked channels, and a “Reset All” button that matches `/reset-settings`.

---

## [2.6.3-exp] - 2026-02-09 (Experimental)

### Changed

- **Discord safe metadata**: Tightened command descriptions for `/image` and `/context` so global sync does not fail on Discord’s length limits.

---

## [2.6.2-exp] - 2026-02-08 (Experimental)

### Added

- **Scoped context and filters**: Introduced tuple based `context_key`s to isolate DMs, tracked channels, threads, and mentions, plus `/context` filters like `include_user` and `exclude_user` for precise history loading.
- **Admin and cooldown tooling**: Added multi admin support via `discord_admin_ids`, per command cooldowns in `config.cooldowns`, and a global `ErrorHandler` cog for clean cooldown and permission errors.

### Changed

- **Settings and visibility**: Reworked `/settings` into a richer UI, made settings changes public in tracked contexts, and standardized context loading messages so everyone sees when context is active.
- **Help and processors**: Converted `/help` to an embed to stay within Discord limits and updated all processors to respect the new context scoping, history keys, and pending context model.

---

## [2.6.0-exp] - 2026-02-07 (Experimental)

### Added

- **Multi-attachment support and reply chains**: Techiee can process all attachments in a message together, and uses `utils.reply_chain` to pull reply chains into Gemini context so it sees earlier text and images when you reply.
- **Reactions, summaries, and context**: Added reaction controls for delete / regenerate, a `/conversation-summary` command for quick recaps, and the first `/context` implementation for loading recent channel history as temporary AI context.

### Changed

- **Router and processors**: Refactored router and multimodal processors to accept lists of attachments, share response tracking, and keep history in a consistent format.
- **System prompt basics**: Included current date/time plus user identification in the system prompt so responses are time aware and user specific.

---

## [2.5.0] - 2026-02-07

### Added
- **Dynamic Date/Time Awareness**: Techiee now knows the current date and time in every conversation.
- **User Identification**: System prompt now includes the user's display name and @username.
- **System Prompt Paid Feature Notes**: System prompt now informs Techiee that image generation and Google Search grounding require a paid API key.
- **`/context` Command**: New slash command to load recent channel messages as context.
  - `count` parameter: Number of messages to load (1-50, default: 10).
  - `lasts_for` parameter: Context persists for multiple messages (1-20, default: 5).
  - **Channel-aware filtering**: Includes your own messages in non-tracked channels, excludes them in tracked channels/threads.
  - **Auto-response**: In non-tracked channels, Techiee responds to your next messages without needing @mention.
  - Works with all content types: text, images, videos, files, YouTube URLs, and website URLs.

### Changed
- **System Prompt Architecture**: Converted static `system_instruction` to a dynamic `get_system_instruction()` function that generates context-aware prompts.
- **System Prompt update**: Updated system prompt slightly to clarify humor and sass.
- **Configs Reorganization**: Reorganized `config.py` for better organization.
- **Google Search Grounding**: Changed Google search grounding tool on/off switching from being manual code un-commenting to a toggle in `config.py`

---

## [2.4.0] - 2026-01-28

### Added
- **503 Error Retry Button**: Implemented a retry mechanism for "Server Overloaded" (503) errors.
  - Interactive retry button with a countdown (3s).
  - Only the original message author can use it.
  - Automatic error handling: button updates to reflect retry status and failure counts.
  - Error message is automatically deleted and replaced with the actual response upon successful retry.

---

## [2.3.0] - 2026-01-27

### Added
- **Image Generation**: Added `/image` command to generate or edit images using Nano Banana. Note: Requires a paid API key, will return error 429 with a free key.
- **Modular Cog Architecture**: Completely reorganized codebase into Discord.py cogs for better maintainability.
  - **Processors** (`cogs/processors/`): Separate cogs for each content type (text, images, videos, files, YouTube, websites).
  - **Commands** (`cogs/commands/`): Logically grouped slash commands (admin, general, settings, image_gen).
  - **Router** (`cogs/router.py`): Central message dispatcher that routes to appropriate processors.
  - **Utils** (`utils/`): Shared utilities for Gemini API calls and helper functions.
- **Multimodal Chat History**: Implemented support for multimodal chat history. Images, videos, files, etc. are now included in the chat history.
- **API Key Rotation**: Implemented automatic API key rotation for extended usage.

### Changed
- **Main File**: Reduced from ~880 lines to ~75 lines, now just loads cogs.
- **Code Organization**: AI generation logic in `utils/gemini.py`, routing logic in cogs.

### Fixed
- **Bot Mention Support**: Bot now responds when @ mentioned in any channel, as intended.
- **Public Thread Creation**: Threads are now created as public instead of private, as intended.

---

## [2.2.0] - 2026-01-26

### Added
- **`/forget` Command**: New slash command to clear message history, replacing the old keyword-based method.
- **Discord Reply Feature**: Bot now uses Discord's native reply feature when responding to messages, making it easier to track conversations.
- **Video Processing Logic**: Added a separate function for video attachments to wait for them to finish processing on Google's side, so the bot can reply to them. Times out after 120 seconds.

### Changed
- **History Reset**: Replaced keyword-based history reset ("CLEAR HISTORY", etc.) with the cleaner `/forget` slash command.
- **Help Text**: Improved formatting and clarity, corrected default thinking level to `minimal`.

### Fixed
- **Typing Indicator**: Improved management of the Discord typing indicator to ensure it remains active during long response generations and cancels correctly upon message delivery.

---

## [2.1.0] - 2026-01-26

### Added
- **Centralized Configuration**: Moved Gemini generation settings to `config.py` for easier management.
- **Experimental Grounding**: Added integration for Google Search grounding tool (currently commented out due to API tier requirements).

### Changed
- **Thinking Defaults**: Updated the default thinking level for the AI.
- **Command Management**: Enhanced global command synchronization logic for better reliability.
- **Clarified docs**: Updated the README, SETUP and CHANGELOG files, and updated a few comments in `config.py` and `Techiee.py`

---

## [2.0.0] - 2026-01-21

### Added
- **Slash Commands**:
  - `/thinking`: Adjustable reasoning depth (minimal, low, medium, high).
  - `/persona`: Custom AI personality persistence across sessions.
- **Contextual Settings**: Implemented per-user and per-thread memory for persona and thinking level settings.
- **Files API Integration**: Enhanced handling of large attachments using Google's Gemini Files API.
- **Improved Tool Support**: Integrated `UrlContext` tool for enhanced processing of website links.

### Changed
- **SDK Migration**: Switched to the new `google-genai` SDK for modern feature support.
- **Model Upgrade**: Updated model to `gemini-3-flash-preview`.
- **Dependencies**: The Google GenAI SDK and Files API now handle most file and URL processing, which allowed for 5 dependencies to be removed while still keeping the same capabilities.
