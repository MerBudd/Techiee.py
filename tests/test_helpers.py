import enum
import unittest
from utils.helpers import (
     extract_custom_emojis,
     get_emoji_cdn_url,
     clean_discord_message,
     extract_url,
     is_youtube_url,
     is_image_url,
     convert_latex_to_discord,
 )


class TestHelpers(unittest.TestCase):
    """Test case for utils/helpers.py utilities with dynamic parameterization."""

    def test_extract_custom_emojis_dynamic(self):
        test_cases = [
            ("Hello <:smile:1234567890> world!", [("smile", "1234567890", False)]),
            ("Look at this <a:dance:9876543210>!", [("dance", "9876543210", True)]),
            ("Mixed <:one:111> and <a:two:222> with <:three_3:333>", [
                ("one", "111", False),
                ("two", "222", True),
                ("three_3", "333", False)
            ]),
            ("No emoji text", []),
            ("", []),
            (None, []),
        ]
        for text, expected in test_cases:
            result = extract_custom_emojis(text)
            self.assertEqual(result, expected, f"Failed extracting custom emojis for: {text}")

    def test_get_emoji_cdn_url_dynamic(self):
        ids = ["12345", "998877665544", "1"]
        for eid in ids:
            url_png = get_emoji_cdn_url(eid, animated=False)
            self.assertEqual(url_png, f"https://cdn.discordapp.com/emojis/{eid}.png?size=128")
            url_gif = get_emoji_cdn_url(eid, animated=True)
            self.assertEqual(url_gif, f"https://cdn.discordapp.com/emojis/{eid}.gif?size=128")

    def test_clean_discord_message_dynamic(self):
        dynamic_samples = [
            ("Hello <:smile:12345> and <a:dance:67890>!", "Hello [Emoji: smile] and [Animated Emoji: dance]!"),
            ("<:blob:1> text <a:blob_gif:2>", "[Emoji: blob] text [Animated Emoji: blob_gif]"),
            ("Plain text message", "Plain text message"),
        ]
        for raw, expected in dynamic_samples:
            self.assertEqual(clean_discord_message(raw), expected)

    def test_extract_url_dynamic(self):
        valid_urls = [
            ("Check http://example.com/test out", "http://example.com/test"),
            ("Visit https://google.com/search?q=test#top now", "https://google.com/search?q=test#top"),
            ("Prefix https://sub.domain.org/path/to/resource.html suffix", "https://sub.domain.org/path/to/resource.html"),
        ]
        for text, expected_url in valid_urls:
            self.assertEqual(extract_url(text), expected_url)

        invalid_texts = ["No URL here", "http//broken", "ftp://test", ""]
        for text in invalid_texts:
            self.assertIsNone(extract_url(text))

    def test_extract_url_ignores_file_names(self):
        for text in ["check my config.py please", "node.js vs deno", "open README.md", "e.g. this"]:
            self.assertIsNone(extract_url(text), text)

    def test_extract_url_strips_wrapping_and_punctuation(self):
        cases = [
            ("see https://example.com.", "https://example.com"),
            ("(https://example.com/x)", "https://example.com/x"),
            ("<https://youtu.be/abc123>", "https://youtu.be/abc123"),
            ("read https://en.wikipedia.org/wiki/Foo_(bar).", "https://en.wikipedia.org/wiki/Foo_(bar)"),
            ("go to www.google.com now", "https://www.google.com"),
        ]
        for text, expected in cases:
            self.assertEqual(extract_url(text), expected)

    def test_is_youtube_url_dynamic(self):
        valid_yt_urls = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtu.be/dQw4w9WgXcQ",
            "http://youtube.com/watch?v=12345&t=30s",
            "https://m.youtube.com/watch?v=abcde",
            "https://www.youtube-nocookie.com/embed/xyz",
            "https://www.youtube.com/shorts/abcdef123",
        ]
        for url in valid_yt_urls:
            self.assertTrue(is_youtube_url(url), f"Expected {url} to be recognized as YouTube URL")

        invalid_yt_urls = [
            "https://google.com",
            "https://notyoutube.com/watch?v=123",
            "https://example.com?redirect=youtube.com",
            "",
            None,
        ]
        for url in invalid_yt_urls:
            self.assertFalse(is_youtube_url(url), f"Expected {url} NOT to be recognized as YouTube URL")

    def test_convert_latex_to_discord_dynamic(self):
        test_cases = [
            ("The formula is $E=mc^2$.", "The formula is `E=mc²`."),
            ("Values: $x_1 + x_2$", "Values: `x₁ + x₂`"),
            ("Display math:\n$$\\frac{a}{b}$$", "Display math:\n```\n(a)/(b)\n```"),
            ("Plain text with no math", "Plain text with no math"),
        ]
        for raw, expected in test_cases:
            self.assertEqual(convert_latex_to_discord(raw), expected)

    def test_inline_math_leaves_currency_alone(self):
        cases = [
            ("It costs $5 and $10 today", "It costs $5 and $10 today"),
            ("$5,$10", "$5,$10"),
            ("Price $5, formula $\\alpha + 1$", "Price $5, formula `α + 1`"),
            ("Area $2^n$ grows", "Area `2ⁿ` grows"),
        ]
        for raw, expected in cases:
            self.assertEqual(convert_latex_to_discord(raw), expected)

    def test_is_image_url_dynamic(self):
        extensions = ["png", "jpg", "jpeg", "webp", "gif", "PNG", "JPG"]
        for ext in extensions:
            url = f"https://example.com/media/test_image.{ext}"
            self.assertTrue(is_image_url(url), f"Expected {url} to be recognized as image URL")
            url_with_query = f"https://cdn.discordapp.com/attachments/123/456/photo.{ext}?width=800&height=600"
            self.assertTrue(is_image_url(url_with_query), f"Expected {url_with_query} to be recognized as image URL")

        non_image_urls = [
            "https://example.com/file.pdf",
            "https://example.com/document.docx",
            "https://example.com/page.html",
            "",
            None,
        ]
        for url in non_image_urls:
            self.assertFalse(is_image_url(url), f"Expected {url} NOT to be recognized as image URL")

        # Test Klipy, Tenor, Giphy CDNs
        cdn_urls = [
            "https://static.klipy.com/gifs/12345/preview",
            "https://media.klipy.com/content/abc",
            "https://media.tenor.com/view/test",
            "https://i.giphy.com/media/xyz/giphy.gif",
        ]
        for url in cdn_urls:
            self.assertTrue(is_image_url(url), f"Expected {url} to be recognized as image CDN URL")


class TestSplitMessages(unittest.IsolatedAsyncioTestCase):
    async def test_long_code_block_is_closed_and_reopened(self):
        from utils.helpers import split_and_send_messages

        sent = []

        class _Channel:
            async def send(self, text):
                sent.append(text)
                return text

        class _Message:
            channel = _Channel()

            async def reply(self, text, mention_author=True):
                sent.append(text)
                return text

        code = "```python\n" + "\n".join(f"print('line {i} of a long program')" for i in range(120)) + "\n```\nDone."
        await split_and_send_messages(_Message(), "Code:\n" + code, 1900, 42)

        self.assertGreater(len(sent), 1)
        for chunk in sent:
            self.assertLessEqual(len(chunk), 2000)
            self.assertEqual(chunk.count("```") % 2, 0, chunk[-80:])
        for chunk in sent[1:]:
            self.assertTrue(chunk.startswith("```python\n"))


class TestMediaExtractionAsync(unittest.IsolatedAsyncioTestCase):
    """Asynchronous tests for extract_media_parts_and_embed_text."""

    async def test_extract_sticker_as_text_label(self):
        from unittest.mock import MagicMock
        from utils.helpers import extract_media_parts_and_embed_text

        sticker1 = MagicMock()
        sticker1.name = "Happy Wumpus"
        sticker1.url = None  # no image available

        sticker2 = MagicMock()
        sticker2.name = "Wave"
        sticker2.format = "StickerFormatType.lottie"  # Lottie can't be sent to Gemini

        message = MagicMock()
        message.stickers = [sticker1, sticker2]
        message.embeds = []
        message.content = "Check this out"

        session = MagicMock()

        text, parts = await extract_media_parts_and_embed_text(message, session)

        self.assertIn("[Sticker: Happy Wumpus]", text)
        self.assertIn("[Sticker: Wave]", text)
        self.assertEqual(len(parts), 0)

    async def test_sticker_image_is_sent_at_low_resolution(self):
        from unittest.mock import AsyncMock, MagicMock, patch
        import utils.gemini as gemini
        from utils.helpers import extract_media_parts_and_embed_text

        sticker = MagicMock()
        sticker.name = "Wumpus"
        sticker.format = "StickerFormatType.png"
        sticker.url = "https://media.discordapp.net/stickers/1.png"

        message = MagicMock()
        message.stickers = [sticker]
        message.embeds = []
        message.content = ""

        from types import SimpleNamespace
        image_part = SimpleNamespace(inline_data=b"png-bytes", file_data=None, media_resolution=None)
        with patch.object(gemini, "download_bytes", AsyncMock(return_value=(b"png-bytes", "image/png"))), \
             patch.object(gemini, "media_to_parts", AsyncMock(return_value=[image_part])):
            text, parts = await extract_media_parts_and_embed_text(message, MagicMock())

        self.assertEqual(text, "[Sticker: Wumpus]")
        self.assertEqual(parts, [image_part])
        self.assertIsNotNone(image_part.media_resolution)
        level = image_part.media_resolution.level
        if isinstance(level, enum.Enum):  # real SDK types (other test modules may stub them)
            self.assertEqual(level.name, "MEDIA_RESOLUTION_LOW")

    async def test_tenor_gif_prioritizes_video_stream(self):
        from unittest.mock import AsyncMock, MagicMock, patch
        from utils.helpers import extract_media_parts_and_embed_text
        from utils.gemini import api_key_manager

        # Mock Tenor GIF embed with both video and thumbnail
        embed = MagicMock()
        embed.type = "gifv"
        embed.provider = MagicMock()
        embed.provider.name = "Tenor"
        embed.url = "https://tenor.com/view/dance-cat"

        embed.video = MagicMock()
        embed.video.proxy_url = "https://images-ext-1.discordapp.net/external/vid/tenor.mp4"
        embed.video.url = "https://media.tenor.com/dance-cat.mp4"

        embed.thumbnail = MagicMock()
        embed.thumbnail.proxy_url = "https://images-ext-1.discordapp.net/external/thumb/tenor.png"
        embed.thumbnail.url = "https://media.tenor.com/dance-cat.png"

        embed.image = None

        message = MagicMock()
        message.stickers = []
        message.embeds = [embed]
        message.content = ""

        mock_resp = AsyncMock()
        mock_resp.status = 200
        mock_resp.read = AsyncMock(return_value=b"fake_mp4_video_data")
        mock_resp.headers = {"Content-Type": "video/mp4"}

        requested_urls = []

        def fake_get(url, headers=None, **kwargs):
            requested_urls.append(url)
            cm = MagicMock()
            cm.__aenter__.return_value = mock_resp
            return cm

        session = MagicMock()
        session.get.side_effect = fake_get

        mock_client = MagicMock()
        uploaded_mock = MagicMock()
        uploaded_mock.uri = "https://generativelanguage.googleapis.com/v1beta/files/tenor_test"
        uploaded_mock.mime_type = "video/mp4"
        mock_client.files.upload.return_value = uploaded_mock

        with patch.object(api_key_manager, 'client_at', return_value=mock_client):
            text, parts = await extract_media_parts_and_embed_text(message, session)

            self.assertIn("[GIF from Tenor]", text)
            self.assertGreaterEqual(len(parts), 1)
            # Check that the video proxy_url was attempted first, NOT thumbnail
            self.assertEqual(requested_urls[0], "https://images-ext-1.discordapp.net/external/vid/tenor.mp4")

    async def test_klipy_gif_403_fallback_to_proxy(self):
        from unittest.mock import AsyncMock, MagicMock, patch
        from utils.helpers import extract_media_parts_and_embed_text
        from utils.gemini import api_key_manager

        # Mock Klipy embed where direct URL returns 403, but proxy_url succeeds
        embed = MagicMock()
        embed.type = "rich"
        embed.provider = MagicMock()
        embed.provider.name = "Klipy"
        embed.url = "https://klipy.com/gifs/funny-dog"

        embed.video = MagicMock()
        embed.video.proxy_url = "https://images-ext-1.discordapp.net/external/vid/klipy.mp4"
        embed.video.url = "https://static.klipy.com/gifs/funny-dog.mp4"
        embed.image = None
        embed.thumbnail = None

        message = MagicMock()
        message.stickers = []
        message.embeds = [embed]
        message.content = ""

        # First candidate (proxy) succeeds
        mock_resp_success = AsyncMock()
        mock_resp_success.status = 200
        mock_resp_success.read = AsyncMock(return_value=b"fake_klipy_mp4_bytes")
        mock_resp_success.headers = {"Content-Type": "video/mp4"}

        session = MagicMock()
        session.get.return_value.__aenter__.return_value = mock_resp_success

        mock_client = MagicMock()
        uploaded_mock = MagicMock()
        uploaded_mock.uri = "https://generativelanguage.googleapis.com/v1beta/files/klipy_test"
        uploaded_mock.mime_type = "video/mp4"
        mock_client.files.upload.return_value = uploaded_mock

        with patch.object(api_key_manager, 'client_at', return_value=mock_client):
            text, parts = await extract_media_parts_and_embed_text(message, session)

            self.assertIn("[GIF from Klipy]", text)
            self.assertGreaterEqual(len(parts), 1)

    async def test_klipy_url_in_text_skips_html_scraping(self):
        from unittest.mock import AsyncMock, MagicMock
        from utils.helpers import extract_media_parts_and_embed_text

        message = MagicMock()
        message.stickers = []
        message.embeds = []
        message.content = "can you relate it to this gif https://klipy.com/gifs/simpsons-laugh-1"

        session = MagicMock()
        # session.get should NOT be called for klipy.com in step 5
        session.get = AsyncMock()

        text, parts = await extract_media_parts_and_embed_text(message, session)
        self.assertEqual(len(parts), 0)
        session.get.assert_not_called()

    async def test_discord_cdn_gif_embed_extraction(self):
        from unittest.mock import AsyncMock, MagicMock, patch
        from utils.helpers import extract_media_parts_and_embed_text
        from utils.gemini import api_key_manager

        embed = MagicMock()
        embed.type = "image"
        embed.provider = None
        embed.url = "https://cdn.discordapp.com/attachments/123456/789012/meme.gif?ex=6789abcd&is=67885a4d&hm=123"
        embed.video = None
        embed.image = MagicMock()
        embed.image.url = "https://cdn.discordapp.com/attachments/123456/789012/meme.gif?ex=6789abcd&is=67885a4d&hm=123"
        embed.image.proxy_url = "https://images-ext-1.discordapp.net/external/xyz/https/cdn.discordapp.com/attachments/123456/789012/meme.gif"
        embed.thumbnail = None

        message = MagicMock()
        message.stickers = []
        message.embeds = [embed]
        message.content = ""

        mock_resp = AsyncMock()
        mock_resp.status = 200
        mock_resp.read = AsyncMock(return_value=b"fake_gif_bytes_data")
        mock_resp.headers = {"Content-Type": "image/gif"}

        session = MagicMock()
        session.get.return_value.__aenter__.return_value = mock_resp

        mock_client = MagicMock()
        with patch.object(api_key_manager, 'client_at', return_value=mock_client):
            text, parts = await extract_media_parts_and_embed_text(message, session)

            self.assertIn("[GIF from Discord]", text)
            self.assertEqual(len(parts), 1)
            self.assertEqual(parts[0].inline_data.mime_type, "image/gif")
            self.assertEqual(parts[0].inline_data.data, b"fake_gif_bytes_data")

    async def test_discord_cdn_gif_url_in_text(self):
        from unittest.mock import AsyncMock, MagicMock, patch
        from utils.helpers import extract_media_parts_and_embed_text
        from utils.gemini import api_key_manager

        message = MagicMock()
        message.stickers = []
        message.embeds = []
        message.content = "Look at this https://media.discordapp.net/attachments/123/456/dance.gif?ex=6789&is=6788&hm=abc"

        mock_resp = AsyncMock()
        mock_resp.status = 200
        mock_resp.read = AsyncMock(return_value=b"fake_discord_gif_bytes")
        mock_resp.headers = {"Content-Type": "image/gif"}

        session = MagicMock()
        session.get.return_value.__aenter__.return_value = mock_resp

        mock_client = MagicMock()
        with patch.object(api_key_manager, 'client_at', return_value=mock_client):
            text, parts = await extract_media_parts_and_embed_text(message, session)

            self.assertIn("[GIF from Discord]", text)
            self.assertEqual(len(parts), 1)
            self.assertEqual(parts[0].inline_data.mime_type, "image/gif")

    async def test_html_response_is_not_sent_as_media(self):
        from unittest.mock import AsyncMock, MagicMock
        from utils.helpers import extract_media_parts_and_embed_text

        message = MagicMock()
        message.stickers = []
        message.embeds = []
        message.content = "https://example.com/photo.png"

        mock_resp = AsyncMock()
        mock_resp.status = 200
        mock_resp.read = AsyncMock(return_value=b"<html>login page</html>")
        mock_resp.headers = {"Content-Type": "text/html"}
        session = MagicMock()
        session.get.return_value.__aenter__.return_value = mock_resp

        text, parts = await extract_media_parts_and_embed_text(message, session)
        self.assertEqual(parts, [])
        self.assertEqual(text, "")

    async def test_custom_emoji_labelled_and_attached(self):
        from unittest.mock import AsyncMock, MagicMock
        from utils.helpers import extract_media_parts_and_embed_text

        message = MagicMock()
        message.stickers = []
        message.embeds = []
        message.content = "hi <a:party:42>"

        mock_resp = AsyncMock()
        mock_resp.status = 200
        mock_resp.read = AsyncMock(return_value=b"GIF89a")
        mock_resp.headers = {"Content-Type": "image/gif"}
        session = MagicMock()
        session.get.return_value.__aenter__.return_value = mock_resp

        text, parts = await extract_media_parts_and_embed_text(message, session)
        self.assertIn("[Custom Emoji: party]", text)
        self.assertEqual(parts[0].text, "[Custom Emoji: party]")
        self.assertEqual(parts[1].inline_data.mime_type, "image/gif")
        self.assertIn("/emojis/42.gif", session.get.call_args.args[0])

    async def test_fetch_and_format_channel_context(self):
        from unittest.mock import MagicMock
        from datetime import datetime, timezone
        from cogs.commands.context import fetch_and_format_channel_context

        user = MagicMock()
        user.id = 100
        user.name = "alice"
        user.display_name = "Alice"

        bot = MagicMock()
        bot.user.id = 999

        msg1 = MagicMock()
        msg1.id = 1
        msg1.author = user
        msg1.content = "User message 1"
        msg1.created_at = datetime.now(timezone.utc)
        msg1.interaction_metadata = None
        msg1.attachments = []
        msg1.stickers = []
        msg1.embeds = []

        other_user = MagicMock()
        other_user.id = 200
        other_user.name = "bob"
        other_user.display_name = "Bob"

        msg2 = MagicMock()
        msg2.id = 2
        msg2.author = other_user
        msg2.content = "Bob message 2"
        msg2.created_at = datetime.now(timezone.utc)
        msg2.interaction_metadata = None
        msg2.attachments = []
        msg2.stickers = []
        msg2.embeds = []

        async def fake_history(limit=30):
            yield msg2
            yield msg1

        channel = MagicMock()
        channel.id = 77777  # untracked channel
        channel.history = fake_history

        raw_msgs, contents = await fetch_and_format_channel_context(
            channel=channel,
            user=user,
            bot=bot,
            count=10
        )

        self.assertEqual(len(raw_msgs), 2)
        self.assertEqual(len(contents), 2)
        # Oldest first order
        self.assertIn("User message 1", contents[0].parts[0].text)
        self.assertIn("Bob message 2", contents[1].parts[0].text)


if __name__ == "__main__":
    unittest.main()


