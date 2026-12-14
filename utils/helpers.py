"""
Utility functions for message handling and URL processing.
"""
import asyncio
import re
from urllib.parse import urlparse


# --- Pre-compiled Regular Expression Patterns ---
CUSTOM_EMOJI_PATTERN = re.compile(r'<(a?):(\w+):(\d+)>')
ANIMATED_EMOJI_CLEAN_PATTERN = re.compile(r'<a:(\w+):\d+>')
STATIC_EMOJI_CLEAN_PATTERN = re.compile(r'<:(\w+):\d+>')

# A scheme (or "www.") is required, like Discord's own link detection, so file names such as
# "config.py" or "node.js" in normal chat aren't mistaken for websites.
URL_REGEX = re.compile(
    r'(?:https?://|(?=www\.))'
    r'(?:\S+(?::\S*)?@)?'
    r'(?:'
    r'(?!(?:10|127)(?:\.\d{1,3}){3})'
    r'(?!(?:169\.254|192\.168)(?:\.\d{1,3}){2})'
    r'(?!172\.(?:1[6-9]|2\d|3[0-1])(?:\.\d{1,3}){2})'
    r'(?:[1-9]\d?|1\d\d|2[01]\d|22[0-3])'
    r'(?:\.(?:1?\d{1,2}|2[0-4]\d|25[0-5])){2}'
    r'(?:\.(?:[1-9]\d?|1\d\d|2[0-4]\d|25[0-4]))'
    r'|'
    r'(?:www.)?'
    r'(?:[a-z\u00a1-\uffff0-9]-?)*[a-z\u00a1-\uffff0-9]+'
    r'(?:\.(?:[a-z\u00a1-\uffff]{2,}))+'
    r'(?:\.(?:[a-z\u00a1-\uffff]{2,})+)*'
    r')'
    r'(?::\d{2,5})?'
    r'(?:[/?#]\S*)?',
    re.IGNORECASE
)

YOUTUBE_REGEX = re.compile(
    r'^(https?://)?([a-zA-Z0-9_-]+\.)?(youtube|youtu|youtube-nocookie)\.(com|be)/'
    r'(watch\?.*?v=|embed/|v/|shorts/|live/|user/|.+\?v=)?([a-zA-Z0-9_-]{5,})',
    re.IGNORECASE
)

# LaTeX Pre-compiled Patterns
LATEX_FRAC_PATTERN = re.compile(r'\\frac\{([^{}]+)\}\{([^{}]+)\}')
LATEX_SQRT_PATTERN = re.compile(r'\\sqrt\{([^{}]+)\}')
LATEX_NTHROOT_PATTERN = re.compile(r'\\sqrt\[([^\]]+)\]\{([^{}]+)\}')
LATEX_SUPERSCRIPT_PATTERN = re.compile(r'\^\{([^{}]+)\}|\^([0-9n+-])')
LATEX_SUBSCRIPT_PATTERN = re.compile(r'_\{([^{}]+)\}|_([0-9a-z])')
LATEX_TEXT_PATTERN = re.compile(r'\\text\{([^{}]+)\}')
LATEX_MATHRM_PATTERN = re.compile(r'\\mathrm\{([^{}]+)\}')
LATEX_MATHBF_PATTERN = re.compile(r'\\mathbf\{([^{}]+)\}')
LATEX_DISPLAY_MATH_PATTERN = re.compile(r'\$\$([^\$]+)\$\$')
# Inline math must hug its delimiters ("$x^2$", not "$5 and $") and the closing "$" must not be
# followed by a digit, so currency like "$5 and $10" is left alone.
LATEX_INLINE_MATH_PATTERN = re.compile(r'(?<!\$)\$(?!\s)([^\$\n]+?)(?<!\s)\$(?![\d\$])')

# Opening/closing code fences at the start of a line; group 1 is the language (if any).
CODE_FENCE_PATTERN = re.compile(r'^[ \t]*```([\w+#.-]*)', re.MULTILINE)

IMAGE_EXTENSIONS = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.avif', '.bmp', '.heic', '.svg')

# Hosts whose pages are GIFs/images (their media arrives through Discord embeds) and Discord's own hosts.
GIF_PLATFORM_DOMAINS = ("tenor.com", "giphy.com", "klipy.com", "gfycat.com", "imgur.com")
DISCORD_DOMAINS = ("cdn.discordapp.com", "media.discordapp.net", "discordapp.net", "discordapp.com", "discord.com")


def extract_custom_emojis(text):
    """Extract custom emoji info from Discord message text.
    
    Parses <:name:id> and <a:name:id> patterns.
    
    Returns:
        List of (name, id, animated) tuples.
    """
    if not text:
        return []
    matches = CUSTOM_EMOJI_PATTERN.findall(text)
    return [(name, emoji_id, animated == 'a') for animated, name, emoji_id in matches]


def get_emoji_cdn_url(emoji_id, animated=False):
    """Get the CDN URL for a custom Discord emoji.
    
    Args:
        emoji_id: The emoji ID string
        animated: Whether the emoji is animated
    
    Returns:
        CDN URL string
    """
    ext = 'gif' if animated else 'png'
    return f"https://cdn.discordapp.com/emojis/{emoji_id}.{ext}?size=128"


async def split_and_send_messages(message, text, max_length, user_id=None):
    """Split long messages and send them sequentially, using reply for first message.
    
    Features:
    - Does not cut words in the middle
    - Preserves markdown formatting by cutting before markdown elements
    - Adds "... [m/n]" indicators (no "..." on final message)
    - Mentions the user in 2nd and later split messages for notification visibility
    
    Args:
        message: The Discord message to reply to
        text: The text content to send
        max_length: Maximum length per message
        user_id: Optional user ID to mention in continuation messages
        
    Returns:
        List of sent discord.Message objects
    """
    sent_messages = []
    if not text:
        return sent_messages
    
    # If text fits in one message, just send it
    if len(text) <= max_length:
        sent_msg = await message.reply(text, mention_author=True)
        return [sent_msg]
    
    # Reserve space for indicator " ... [XX/XX]" (max 13 chars) + mention " <@USER_ID>" (max ~25 chars)
    mention_reserve = 25 if user_id else 0
    indicator_reserve = 15 + mention_reserve
    effective_max = max_length - indicator_reserve
    
    # Markdown patterns that should not be split in the middle
    # Paired markers: **, *, ~~, __, _, ```, `
    paired_markers = ['```', '**', '__', '~~', '*', '_', '`']
    # Block markers at start of line: >, #, -, numbered lists
    block_markers = ['>', '#', '-', '*']
    
    def count_unclosed_markers(text_chunk):
        """Count unclosed paired markdown markers in a text chunk."""
        unclosed = {}
        for marker in paired_markers:
            # Count occurrences
            count = text_chunk.count(marker)
            # Special handling for triple backticks vs single backticks
            if marker == '`' and '```' in text_chunk:
                # Subtract triple backticks from single backtick count
                count -= text_chunk.count('```') * 3
            if count % 2 != 0:
                unclosed[marker] = True
        return unclosed
    
    def find_safe_cut_point(text, max_pos):
        """Find a safe position to cut the text, respecting word and markdown boundaries."""
        if max_pos >= len(text):
            return len(text)
        
        # Start from max_pos and work backwards to find a space or newline
        cut_pos = max_pos
        
        # First, try to find a newline (best cut point)
        newline_pos = text.rfind('\n', 0, max_pos)
        if newline_pos > max_pos * 0.5:  # Only use if it's not too far back
            # Check if the next line starts with a block marker
            next_line_start = newline_pos + 1
            for marker in block_markers:
                if next_line_start < len(text) and text[next_line_start:].startswith(marker):
                    return newline_pos + 1  # Cut right before the block marker line
            return newline_pos + 1
        
        # Find the last space before max_pos
        space_pos = text.rfind(' ', 0, max_pos)
        if space_pos > max_pos * 0.3:  # Only use if it's not too far back
            cut_pos = space_pos + 1
        else:
            # If no good space found, just cut at max_pos
            cut_pos = max_pos
        
        # Check for unclosed markdown markers
        chunk = text[:cut_pos]
        unclosed = count_unclosed_markers(chunk)
        
        if unclosed:
            # Find the last occurrence of any unclosed marker and cut before it
            for marker in unclosed:
                # Find the last opening of this marker
                last_marker_pos = chunk.rfind(marker)
                if last_marker_pos > 0:
                    # Cut before the word containing this marker
                    # Find the start of the word
                    word_start = chunk.rfind(' ', 0, last_marker_pos)
                    if word_start == -1:
                        word_start = chunk.rfind('\n', 0, last_marker_pos)
                    if word_start == -1:
                        word_start = 0
                    else:
                        word_start += 1
                    
                    if word_start > 0:
                        cut_pos = min(cut_pos, word_start)
        
        # Make sure we don't cut in the middle of a word
        # If cut_pos is not at a space/newline, move back to the last space
        if cut_pos < len(text) and cut_pos > 0:
            if text[cut_pos - 1] not in ' \n' and (cut_pos >= len(text) or text[cut_pos] not in ' \n'):
                # We're in the middle of a word, find the last space
                last_space = text.rfind(' ', 0, cut_pos)
                if last_space > 0:
                    cut_pos = last_space + 1
                else:
                    # Check for newline
                    last_newline = text.rfind('\n', 0, cut_pos)
                    if last_newline > 0:
                        cut_pos = last_newline + 1
        
        return max(1, cut_pos)  # Ensure we always make progress
    
    # Split the text into chunks
    chunks = []
    remaining = text
    
    while remaining:
        if len(remaining) <= effective_max:
            chunks.append(remaining)
            break
        
        cut_pos = find_safe_cut_point(remaining, effective_max)
        chunk = remaining[:cut_pos].rstrip()
        chunks.append(chunk)
        remaining = remaining[cut_pos:].lstrip()

    # A code block longer than one message gets split inside its fence: close it at the end of the
    # chunk and reopen it (same language) at the start of the next one, so formatting survives.
    # (max_length is kept ~100 chars under Discord's 2000 limit, which leaves room for the fences.)
    open_fence = None
    for i, chunk in enumerate(chunks):
        if open_fence is not None:
            chunk = f"{open_fence}\n{chunk}"
        open_fence = None
        if chunk.count("```") % 2 == 1:
            languages = CODE_FENCE_PATTERN.findall(chunk)
            open_fence = f"```{languages[-1] if languages else ''}"
            if i < len(chunks) - 1:
                chunk = f"{chunk}\n```"
        chunks[i] = chunk
    
    # Add indicators to each chunk
    # For continuation messages (2nd and later), add user mention after indicator
    user_mention = f" <@{user_id}>" if user_id else ""
    total = len(chunks)
    for i in range(len(chunks)):
        if i == 0:
            # First message - no mention needed (it's a reply with mention_author=True)
            if total > 1:
                chunks[i] = f"{chunks[i]}... [{i+1}/{total}]"
            # If only one chunk, it was already handled above, but just in case
        elif i < total - 1:
            # Middle messages - add "... [m/n]" and user mention
            chunks[i] = f"{chunks[i]}... [{i+1}/{total}]{user_mention}"
        else:
            # Last message - just add "[m/n]" without dots, but with user mention
            chunks[i] = f"{chunks[i]} [{i+1}/{total}]{user_mention}"
    
    # Send the messages and return sent message objects
    for idx, chunk in enumerate(chunks):
        if idx == 0:
            sent_msg = await message.reply(chunk, mention_author=True)
        else:
            sent_msg = await message.channel.send(chunk)
        sent_messages.append(sent_msg)
    return sent_messages


def clean_discord_message(input_string):
    """Clean Discord message, translating custom emojis.
    
    - Custom emojis <:name:id> → [Emoji: name]
    - Animated emojis <a:name:id> → [Animated Emoji: name]
    - Unicode emojis are left untouched
    - Mentions and timestamps are kept intact to provide context to the bot
    """
    cleaned = ANIMATED_EMOJI_CLEAN_PATTERN.sub(r'[Animated Emoji: \1]', input_string)
    cleaned = STATIC_EMOJI_CLEAN_PATTERN.sub(r'[Emoji: \1]', cleaned)
    return cleaned.strip()


# Characters that usually end a sentence or wrap a link rather than belong to it.
_URL_TRAILING_PUNCTUATION = '.,;:!?\'">)]}*_~|'


def extract_url(string):
    """Extract the first http(s)/www URL from a string (without trailing punctuation or <> wrapping)."""
    if not string:
        return None
    match = URL_REGEX.search(string)
    if not match:
        return None
    url = match.group(0)
    while url and url[-1] in _URL_TRAILING_PUNCTUATION:
        # Keep a closing bracket that belongs to the URL, e.g. https://en.wikipedia.org/wiki/Foo_(bar)
        if url[-1] == ")" and url.count("(") >= url.count(")"):
            break
        url = url[:-1]
    if url.lower().startswith("www."):
        url = f"https://{url}"
    return url


def is_youtube_url(url):
    """Check if URL is a YouTube URL."""
    if not url or not isinstance(url, str):
        return False
    return YOUTUBE_REGEX.match(url.strip()) is not None


# Greek letters and math symbol lookup tables for LaTeX conversion
_GREEK_LOWER = {
    r'\\alpha': 'α', r'\\beta': 'β', r'\\gamma': 'γ', r'\\delta': 'δ',
    r'\\epsilon': 'ε', r'\\zeta': 'ζ', r'\\eta': 'η', r'\\theta': 'θ',
    r'\\iota': 'ι', r'\\kappa': 'κ', r'\\lambda': 'λ', r'\\mu': 'μ',
    r'\\nu': 'ν', r'\\xi': 'ξ', r'\\pi': 'π', r'\\rho': 'ρ',
    r'\\sigma': 'σ', r'\\tau': 'τ', r'\\upsilon': 'υ', r'\\phi': 'φ',
    r'\\chi': 'χ', r'\\psi': 'ψ', r'\\omega': 'ω',
}

_GREEK_UPPER = {
    r'\\Alpha': 'Α', r'\\Beta': 'Β', r'\\Gamma': 'Γ', r'\\Delta': 'Δ',
    r'\\Epsilon': 'Ε', r'\\Zeta': 'Ζ', r'\\Eta': 'Η', r'\\Theta': 'Θ',
    r'\\Iota': 'Ι', r'\\Kappa': 'Κ', r'\\Lambda': 'Λ', r'\\Mu': 'Μ',
    r'\\Nu': 'Ν', r'\\Xi': 'Ξ', r'\\Pi': 'Π', r'\\Rho': 'Ρ',
    r'\\Sigma': 'Σ', r'\\Tau': 'Τ', r'\\Upsilon': 'Υ', r'\\Phi': 'Φ',
    r'\\Chi': 'Χ', r'\\Psi': 'Ψ', r'\\Omega': 'Ω',
}

_MATH_SYMBOLS = {
    r'\\times': '×', r'\\div': '÷', r'\\pm': '±', r'\\mp': '∓',
    r'\\cdot': '·', r'\\ast': '∗', r'\\star': '★',
    r'\\leq': '≤', r'\\geq': '≥', r'\\neq': '≠', r'\\approx': '≈',
    r'\\equiv': '≡', r'\\sim': '∼', r'\\propto': '∝',
    r'\\infty': '∞', r'\\partial': '∂', r'\\nabla': '∇',
    r'\\sum': '∑', r'\\prod': '∏', r'\\int': '∫',
    r'\\forall': '∀', r'\\exists': '∃', r'\\in': '∈', r'\\notin': '∉',
    r'\\subset': '⊂', r'\\supset': '⊃', r'\\subseteq': '⊆', r'\\supseteq': '⊇',
    r'\\cup': '∪', r'\\cap': '∩', r'\\emptyset': '∅',
    r'\\rightarrow': '→', r'\\leftarrow': '←', r'\\leftrightarrow': '↔',
    r'\\Rightarrow': '⇒', r'\\Leftarrow': '⇐', r'\\Leftrightarrow': '⇔',
    r'\\to': '→', r'\\gets': '←',
    r'\\angle': '∠', r'\\degree': '°', r'\\circ': '°',
    r'\\perp': '⊥', r'\\parallel': '∥',
    r'\\ldots': '…', r'\\cdots': '⋯', r'\\vdots': '⋮',
    r'\\therefore': '∴', r'\\because': '∵',
    r'\\left|': '|', r'\\right|': '|',
    r'\\left(': '(', r'\\right)': ')',
    r'\\left[': '[', r'\\right]': ']',
    r'\\left\\{': '{', r'\\right\\}': '}',
    r'\\{': '{', r'\\}': '}',
    r'\\quad': '  ', r'\\qquad': '    ', r'\\ ': ' ',
}

_SUPERSCRIPT_MAP = {
    '0': '⁰', '1': '¹', '2': '²', '3': '³', '4': '⁴',
    '5': '⁵', '6': '⁶', '7': '⁷', '8': '⁸', '9': '⁹',
    '+': '⁺', '-': '⁻', '=': '⁼', '(': '⁽', ')': '⁾',
    'n': 'ⁿ', 'i': 'ⁱ',
}

_SUBSCRIPT_MAP = {
    '0': '₀', '1': '₁', '2': '₂', '3': '₃', '4': '₄',
    '5': '₅', '6': '₆', '7': '₇', '8': '₈', '9': '₉',
    '+': '₊', '-': '₋', '=': '₌', '(': '₍', ')': '₎',
    'a': 'ₐ', 'e': 'ₑ', 'o': 'ₒ', 'x': 'ₓ',
    'i': 'ᵢ', 'j': 'ⱼ', 'n': 'ₙ', 'r': 'ᵣ', 'u': 'ᵤ', 'v': 'ᵥ',
}

_ALL_GREEK_LETTERS = {**_GREEK_LOWER, **_GREEK_UPPER}


def _convert_latex_content(latex_text):
    """Convert LaTeX notation within a math block to Unicode."""
    result = latex_text
    
    # Replace Greek letters
    for latex, unicode_char in _ALL_GREEK_LETTERS.items():
        result = re.sub(latex, unicode_char, result)
    
    # Replace math symbols
    for latex, unicode_char in _MATH_SYMBOLS.items():
        result = re.sub(re.escape(latex.replace('\\\\', '\\')), unicode_char, result)
    
    # Handle fractions: \frac{a}{b} -> a/b
    result = LATEX_FRAC_PATTERN.sub(r'(\1)/(\2)', result)
    
    # Handle square roots: \sqrt{x} -> √(x)
    result = LATEX_SQRT_PATTERN.sub(r'√(\1)', result)
    
    # Handle nth roots: \sqrt[n]{x} -> ⁿ√(x)
    def nthroot_replace(m):
        n, x = m.group(1), m.group(2)
        n_super = ''.join(_SUPERSCRIPT_MAP.get(c, c) for c in n)
        return f'{n_super}√({x})'
    result = LATEX_NTHROOT_PATTERN.sub(nthroot_replace, result)
    
    # Handle superscripts: ^{xyz} or ^x -> superscript
    def superscript_replace(m):
        content = m.group(1) or m.group(2)
        return ''.join(_SUPERSCRIPT_MAP.get(c, c) for c in content)
    result = LATEX_SUPERSCRIPT_PATTERN.sub(superscript_replace, result)
    
    # Handle subscripts: _{xyz} or _x -> subscript
    def subscript_replace(m):
        content = m.group(1) or m.group(2)
        return ''.join(_SUBSCRIPT_MAP.get(c, c) for c in content)
    result = LATEX_SUBSCRIPT_PATTERN.sub(subscript_replace, result)
    
    # Handle text in math mode: \text{...} -> just the text
    result = LATEX_TEXT_PATTERN.sub(r'\1', result)
    result = LATEX_MATHRM_PATTERN.sub(r'\1', result)
    result = LATEX_MATHBF_PATTERN.sub(r'\1', result)
    
    return result


def convert_latex_to_discord(text):
    """Convert LaTeX math notation to Discord-friendly Unicode text.
    
    ONLY converts content inside $...$ (inline) or $$...$$ (display) delimiters.
    Text outside of these delimiters is left completely untouched.
    
    Args:
        text: Text that may contain LaTeX math notation
    
    Returns:
        Text with LaTeX inside delimiters converted to Unicode
    """
    if not text or '$' not in text:
        return text
    
    result = text
    
    # Process display math first ($$...$$) - wrap in code block
    def replace_display_math(match):
        content = match.group(1)
        converted = _convert_latex_content(content)
        return f'```\n{converted}\n```'
    result = LATEX_DISPLAY_MATH_PATTERN.sub(replace_display_math, result)
    
    # Process inline math ($...$) - wrap in inline code
    def replace_inline_math(match):
        content = match.group(1)
        converted = _convert_latex_content(content)
        return f'`{converted}`'
    result = LATEX_INLINE_MATH_PATTERN.sub(replace_inline_math, result)
    
    return result


def log_new_message(message_type, message, text):
    """Log a new message context-aware, hiding DM contents for privacy."""
    import discord
    from utils.gemini import tracked_threads
    from utils.config_manager import dynamic_config
    
    channel_id = message.channel.id
    if isinstance(message.channel, discord.DMChannel):
        origin = "in DM"
        log_text = "[DM Content Hidden]"
    elif channel_id in tracked_threads:
        origin = "in thread"
        log_text = text
    elif channel_id in dynamic_config.tracked_channels:
        origin = "in tracked channel"
        log_text = text
    else:
        origin = "with @mention"
        log_text = text
        
    print(f"New {message_type} Message FROM: {message.author.name} ({origin}) : {log_text}", flush=True)


DEFAULT_HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,image/svg+xml,video/mp4,video/*,image/*,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://discord.com/",
}

def is_image_url(url: str) -> bool:
    """Check if a URL points to an image or GIF media based on path extension or common image/GIF platforms."""
    if not url:
        return False
    parsed = urlparse(url.lower())
    path = parsed.path
    if any(path.endswith(ext) for ext in IMAGE_EXTENSIONS):
        return True
    if any(domain in parsed.netloc for domain in DISCORD_DOMAINS):
        if any(ext in path for ext in IMAGE_EXTENSIONS) or any(f'format={ext.strip(".")}' in url.lower() for ext in IMAGE_EXTENSIONS):
            return True
    return any(domain in parsed.netloc for domain in GIF_PLATFORM_DOMAINS)




_MESSAGE_URL_PATTERN = re.compile(r'https?://[^\s<>"]+')
# Every label extract_media_parts_and_embed_text writes for a piece of media.
MEDIA_LABEL_PATTERN = re.compile(r'^\[(Sticker: .*|GIF from .*|Custom Emoji: .*|Image Link: .*|.* Image)\]$')


def _embed_media_candidates(embed):
    """Media URLs for an embed, best first (video stream before still image before thumbnail)."""
    candidates = []
    for media in (embed.video, embed.image, embed.thumbnail):
        if media:
            for attr in ("proxy_url", "url"):
                value = getattr(media, attr, None)
                if value:
                    candidates.append(str(value))
    if embed.url and is_image_url(str(embed.url)):
        candidates.append(str(embed.url))
    return list(dict.fromkeys(candidates))


def _embed_provider_label(embed, embed_url):
    if embed.provider and embed.provider.name:
        return embed.provider.name
    if any(d in embed_url for d in DISCORD_DOMAINS):
        return "Discord"
    for key, name in (("klipy", "Klipy"), ("tenor", "Tenor"), ("giphy", "Giphy")):
        if key in embed_url:
            return name
    return "GIF"


def _is_media_embed(embed, provider_name, embed_url):
    if is_youtube_url(embed_url):
        return False  # Gemini reads YouTube links natively; keep the embed as text (title/description)
    return (
        embed.type in ("gifv", "video", "image")
        or provider_name in ("tenor", "giphy", "klipy", "imgur", "gfycat", "discord")
        or any(d in embed_url for d in GIF_PLATFORM_DOMAINS + DISCORD_DOMAINS)
        or embed.video is not None
        or embed.image is not None
        or (embed.thumbnail is not None and is_image_url(str(getattr(embed.thumbnail, 'url', ''))))
        or is_image_url(embed_url)
    )


def _format_rich_embed(embed):
    lines = []
    if embed.title:
        lines.append(f"Title: {embed.title}")
    if embed.author and embed.author.name:
        lines.append(f"Author: {embed.author.name}")
    if embed.description:
        lines.append(f"Description: {embed.description}")
    for field in embed.fields or []:
        lines.append(f"{field.name}: {field.value}")
    if embed.footer and embed.footer.text:
        lines.append(f"Footer: {embed.footer.text}")
    if embed.url:
        lines.append(f"URL: {embed.url}")
    return "[Embed]\n" + "\n".join(lines) + "\n[/Embed]" if lines else None


async def _download_media_parts(session, urls, fallback_mime, low_resolution=False):
    """Try each URL in turn; return Gemini Parts for the first one that yields supported media.

    low_resolution: tokenize the media at low resolution (Gemini 3+/4 per-part media resolution).
    Used for small decorative images like custom emojis and stickers, which don't need full detail.
    """
    from google.genai.types import PartMediaResolution, PartMediaResolutionLevel
    from utils.gemini import (
        EXTRA_MEDIA_MAX_BYTES,
        EXTRA_MEDIA_TIMEOUT,
        detect_mime_type,
        download_bytes,
        is_supported_media_mime,
        media_to_parts,
    )

    for url in urls:
        data, content_type = await download_bytes(session, url, max_bytes=EXTRA_MEDIA_MAX_BYTES, timeout=EXTRA_MEDIA_TIMEOUT)
        if not data:
            continue
        mime = detect_mime_type(content_type, url, fallback=fallback_mime)
        if not is_supported_media_mime(mime):
            print(f"⚠️ Skipping non-media response ({mime}) from {url}", flush=True)
            continue
        parts = await media_to_parts(data, mime)
        if parts:
            if low_resolution:
                for part in parts:
                    if getattr(part, "inline_data", None) is not None or getattr(part, "file_data", None) is not None:
                        part.media_resolution = PartMediaResolution(level=PartMediaResolutionLevel.MEDIA_RESOLUTION_LOW)
            return parts
    return []


async def extract_media_parts_and_embed_text(message, session):
    """Extract enriched text (embeds, stickers, emojis, image links) and media Part objects from a Discord message.

    Downloads GIFs (Tenor, Klipy, Giphy, Discord CDN), custom emojis, stickers and direct image/media
    links, concurrently. Standard Unicode emojis are already in the message text, which Gemini reads
    natively.

    Returns:
        Tuple of (enriched_text_addition: str, media_parts: list[Part])
    """
    from google.genai.types import Part

    async def text_only(label):
        return label, []

    async def media(label, urls, fallback_mime):
        """Media is named in text only when it was actually attached."""
        parts = await _download_media_parts(session, urls, fallback_mime)
        return (label if parts else None), parts

    async def custom_emoji(label, url, fallback_mime):
        """Custom emojis are always named; the image follows its own label."""
        parts = await _download_media_parts(session, [url], fallback_mime, low_resolution=True)
        return label, ([Part(text=label)] + parts if parts else [])

    async def sticker(item):
        """Stickers are always named; PNG/APNG/GIF stickers also send their image (Lottie can't be read)."""
        label = f"[Sticker: {getattr(item, 'name', 'Sticker')}]"
        url = getattr(item, "url", None)
        if not url or "lottie" in str(getattr(item, "format", "")).lower():
            return label, []
        parts = await _download_media_parts(session, [str(url)], "image/png", low_resolution=True)
        return label, parts

    jobs = [sticker(item) for item in getattr(message, 'stickers', None) or []]

    for embed in getattr(message, 'embeds', None) or []:
        provider_name = embed.provider.name.lower() if embed.provider and embed.provider.name else ""
        embed_url = str(embed.url).lower() if embed.url else ""
        if _is_media_embed(embed, provider_name, embed_url):
            candidates = _embed_media_candidates(embed)
            is_gif = embed.type == "gifv" or "gif" in embed_url or any(".gif" in c.lower() for c in candidates)
            provider = _embed_provider_label(embed, embed_url)
            label = f"[GIF from {provider}]" if is_gif else f"[{provider} Image]"
            jobs.append(media(label, candidates, "image/gif" if is_gif else "video/mp4"))
        else:
            formatted = _format_rich_embed(embed)
            if formatted:
                jobs.append(text_only(formatted))

    raw_content = getattr(message, 'content', '') or ''

    for name, emoji_id, animated in extract_custom_emojis(raw_content):
        jobs.append(custom_emoji(f"[Custom Emoji: {name}]", get_emoji_cdn_url(emoji_id, animated), "image/gif" if animated else "image/png"))

    # Direct image/media links. GIF-platform pages are skipped (except imgur): their media arrives through embeds.
    skipped_pages = tuple(d for d in GIF_PLATFORM_DOMAINS if d != "imgur.com")
    for url in dict.fromkeys(_MESSAGE_URL_PATTERN.findall(raw_content)):
        url_lower = url.lower()
        if any(domain in url_lower for domain in skipped_pages) or not is_image_url(url):
            continue
        is_discord_gif = ".gif" in url_lower and any(d in url_lower for d in DISCORD_DOMAINS)
        jobs.append(media("[GIF from Discord]" if is_discord_gif else f"[Image Link: {url}]", [url], ""))

    text_additions = []
    media_parts = []
    for label, parts in await asyncio.gather(*jobs):
        if label:
            text_additions.append(label)
        media_parts.extend(parts)
    return "\n".join(text_additions), media_parts
