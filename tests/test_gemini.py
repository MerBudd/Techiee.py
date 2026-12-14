"""
Unit tests for utils/gemini.py — Native Google GenAI SDK integration.

Tests cover:
- Error classifiers (429, 503, free-tier, transient)
- APIKeyManager key rotation
- execute_with_retry under 429/503 and terminal errors
- Pending context management
- generate_response_with_text & _generate_response
- Media handling (MIME detection, inline vs text parts)
- process_attachments (single and multi-attachment)
- Website (URL context) and YouTube user turns
- Image generation/editing requests (masks, transparency, multiple outputs)
- Media TTL pruning and expired file sanitization
"""
import asyncio
import unittest
from unittest.mock import MagicMock, patch
import sys

# Save original modules to restore later in tearDownModule to prevent test pollution
original_modules = {}
for name in ["google", "google.genai", "google.genai.types", "aiohttp", "config", "utils.config_manager"]:
    original_modules[name] = sys.modules.get(name)

# ---------------------------------------------------------------------------
# Stub out heavy dependencies before importing gemini module
# ---------------------------------------------------------------------------

google_mod = MagicMock()
genai_mod = MagicMock()
types_mod = MagicMock()

class _FileData:
    def __init__(self, file_uri=None, mime_type=None):
        self.file_uri = file_uri
        self.mime_type = mime_type

class _Part:
    def __init__(self, text=None, **kwargs):
        self.text = text
        for k, v in kwargs.items():
            setattr(self, k, v)
    @classmethod
    def from_uri(cls, file_uri=None, mime_type=None, **kwargs):
        return cls(file_uri=file_uri, mime_type=mime_type, file_data=_FileData(file_uri=file_uri, mime_type=mime_type), **kwargs)
    @classmethod
    def from_bytes(cls, **kwargs):
        return cls(**kwargs)
    @classmethod
    def from_text(cls, text):
        return cls(text=text)

class _Content:
    def __init__(self, role="user", parts=None):
        self.role = role
        self.parts = parts or []

types_mod.Part = _Part
types_mod.Content = _Content
types_mod.FileData = _FileData
genai_mod.types = types_mod
genai_mod.Client = MagicMock()

sys.modules["google"] = google_mod
sys.modules["google.genai"] = genai_mod
sys.modules["google.genai.types"] = types_mod
sys.modules["aiohttp"] = MagicMock()

config_mod = MagicMock()
config_mod.gemini_api_keys = ["FAKE_KEY_1", "FAKE_KEY_2"]
config_mod.get_system_instruction = MagicMock(return_value="You are a test bot.")
config_mod.url_context_tool = MagicMock()
config_mod.get_google_search_tool = MagicMock(return_value=None)
config_mod.create_generate_config = MagicMock(return_value=MagicMock())
sys.modules["config"] = config_mod

# Derive default model keys dynamically from config.py for test mocks
try:
    import config as _real_config
    _default_text_model = list(_real_config.text_models.keys())[0]
    _default_image_model = list(_real_config.image_models.keys())[0]
except Exception:
    _default_text_model = "gemini-3.5-flash-lite"
    _default_image_model = "gemini-3.1-flash-lite-image"

config_manager_mod = MagicMock()
dynamic_cfg = MagicMock()
dynamic_cfg.max_history = 10
dynamic_cfg.max_media_history = 3
dynamic_cfg.default_thinking_level = "minimal"
dynamic_cfg.default_text_model = _default_text_model
dynamic_cfg.default_image_model = _default_image_model
dynamic_cfg.default_image_prompt = "Describe this image."
dynamic_cfg.default_pdf_and_txt_prompt = "Summarize this document."
dynamic_cfg.default_url_prompt = "Summarize this URL:"
dynamic_cfg.enable_google_search = False
dynamic_cfg.tracked_channels = [1001, 1002]
dynamic_cfg.request_timeout_seconds = 600
dynamic_cfg.request_hedge_delay_seconds = None
dynamic_cfg.advanced_image_models = {"gemini-nano-banana-3"}
dynamic_cfg.default_aspect_ratio = "1:1"
dynamic_cfg.safety_settings = []
config_manager_mod.dynamic_config = dynamic_cfg
sys.modules["utils.config_manager"] = config_manager_mod

# Import gemini module after stubbing
import utils.gemini as gemini_module  # noqa: E402


def _make_response(text="Hello, world!"):
    resp = MagicMock()
    resp.text = text
    return resp


def run(coro):
    return asyncio.run(coro)


class TestErrorClassifiers(unittest.TestCase):
    """Dynamic test suite for API error classification."""

    def test_is_rate_limit_error(self):
        positive_errors = [
            "429 Resource has been exhausted (e.g. check quota)",
            "Error 429: RESOURCE_EXHAUSTED",
            "Rate limit exceeded (HTTP 429)",
            "429 Quota exceeded for quota metric",
        ]
        for msg in positive_errors:
            self.assertTrue(gemini_module.is_rate_limit_error(Exception(msg)), f"Failed for: {msg}")

        negative_errors = [
            "404 Not Found",
            "500 Internal Server Error",
            "400 Invalid argument provided",
            "Connection reset by peer",
        ]
        for msg in negative_errors:
            self.assertFalse(gemini_module.is_rate_limit_error(Exception(msg)), f"False positive for: {msg}")

    def test_is_free_tier_error(self):
        positive_cases = [
            "429 Rate limit exceeded. Free tier limit reached. Please upgrade or enable billing.",
            "429 Error: not available for free tier models",
            "429 Paid tier required for higher QPS",
        ]
        for msg in positive_cases:
            self.assertTrue(gemini_module.is_free_tier_error(Exception(msg)), f"Failed for: {msg}")

        negative_cases = [
            "429 RESOURCE_EXHAUSTED",
            "503 Service Unavailable",
            "200 OK",
        ]
        for msg in negative_cases:
            self.assertFalse(gemini_module.is_free_tier_error(Exception(msg)), f"False positive for: {msg}")

    def test_is_server_overload_error(self):
        positive_cases = [
            "503 Service Unavailable: Model is overloaded",
            "503 UNAVAILABLE",
            "The model is currently OVERLOADED. Please retry shortly.",
        ]
        for msg in positive_cases:
            self.assertTrue(gemini_module.is_server_overload_error(Exception(msg)), f"Failed for: {msg}")

        negative_cases = [
            "400 Bad Request",
            "404 Model not found",
            "200 OK",
        ]
        for msg in negative_cases:
            self.assertFalse(gemini_module.is_server_overload_error(Exception(msg)), f"False positive for: {msg}")

    def test_is_transient_error(self):
        self.assertTrue(gemini_module.is_transient_error(Exception("500 INTERNAL. An internal error has occurred.")))
        self.assertTrue(gemini_module.is_transient_error(Exception("429 RESOURCE_EXHAUSTED")))
        self.assertTrue(gemini_module.is_transient_error(Exception("503 Model is overloaded")))
        self.assertFalse(gemini_module.is_transient_error(Exception("400 Bad Request: Invalid field")))


class TestApiKeyManager(unittest.TestCase):
    """Dynamic test cases for APIKeyManager rotation and index wrapping."""

    def test_rotation_with_multiple_keys(self):
        keys = ["KEY_A", "KEY_B", "KEY_C"]
        manager = gemini_module.APIKeyManager(keys)
        self.assertEqual(manager.current_index, 0)
        self.assertIn("1 of 3", manager.get_current_key_info())

        rotated = manager.rotate_key()
        self.assertTrue(rotated)
        self.assertEqual(manager.current_index, 1)

        rotated = manager.rotate_key()
        self.assertTrue(rotated)
        self.assertEqual(manager.current_index, 2)

        # Wrap around to 0
        rotated = manager.rotate_key()
        self.assertTrue(rotated)
        self.assertEqual(manager.current_index, 0)

    def test_rotation_with_single_key(self):
        manager = gemini_module.APIKeyManager(["SINGLE_KEY"])
        self.assertFalse(manager.rotate_key())
        self.assertEqual(manager.current_index, 0)


class TestExecuteWithRetry(unittest.TestCase):
    """Test retry logic on transient errors vs fail-fast on permanent errors."""

    def test_retry_success_on_second_attempt(self):
        attempts = 0
        async def _flaky_call(client):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise Exception("429 RESOURCE_EXHAUSTED")
            return "SUCCESS_DATA"

        with patch("asyncio.sleep", return_value=None):
            result = run(gemini_module.execute_with_retry(_flaky_call))
        self.assertEqual(result, "SUCCESS_DATA")
        self.assertEqual(attempts, 2)

    def test_fail_fast_on_non_transient_error(self):
        attempts = 0
        async def _bad_call(client):
            nonlocal attempts
            attempts += 1
            raise ValueError("Invalid schema")

        with self.assertRaises(ValueError):
            run(gemini_module.execute_with_retry(_bad_call))
        self.assertEqual(attempts, 1, "Should not retry non-transient error")

    def test_raises_after_exhausting_keys(self):
        async def _always_overloaded(client):
            raise Exception("503 UNAVAILABLE: model overloaded")

        with patch("asyncio.sleep", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                run(gemini_module.execute_with_retry(_always_overloaded))
        self.assertIn("503", str(ctx.exception))

    def test_each_attempt_gets_a_client(self):
        seen = []
        async def _call(client):
            seen.append(client)
            if len(seen) == 1:
                raise Exception("429 RESOURCE_EXHAUSTED")
            return "ok"

        with patch("asyncio.sleep", return_value=None):
            self.assertEqual(run(gemini_module.execute_with_retry(_call)), "ok")
        self.assertEqual(len(seen), 2)


class TestPendingContextHelpers(unittest.TestCase):
    """Dynamic tests for pending context management."""

    def setUp(self):
        gemini_module.pending_context.clear()

    def test_set_and_decrement_lifecycle(self):
        key = ("user", 12345)
        contents = [gemini_module.Part(text="Contextual memory")]
        gemini_module.set_pending_context(key, contents, remaining_uses=2, listen_channel_id=999)

        self.assertTrue(gemini_module.has_pending_context(key))
        self.assertEqual(gemini_module.get_pending_context_remaining(key), 2)
        self.assertEqual(gemini_module.get_pending_context_channel(key), 999)
        self.assertEqual(len(gemini_module.get_pending_context(key)), 1)
        self.assertTrue(gemini_module.has_auto_respond_for_channel(12345, 999))

        # Decrement to 1
        rem = gemini_module.decrement_pending_context(key)
        self.assertEqual(rem, 1)
        self.assertTrue(gemini_module.has_pending_context(key))

        # Decrement to 0 (auto-clears)
        rem = gemini_module.decrement_pending_context(key)
        self.assertEqual(rem, 0)
        self.assertFalse(gemini_module.has_pending_context(key))

    def test_consume_pending_context(self):
        key = ("tracked", 112233)
        contents = [gemini_module.Part(text="Contextual message")]
        gemini_module.set_pending_context(key, contents, remaining_uses=2)
        
        # First consumption: returns context, decrements to 1
        res1 = gemini_module.consume_pending_context(key, "TestAuthor")
        self.assertEqual(len(res1), 1)
        self.assertEqual(gemini_module.get_pending_context_remaining(key), 1)
        
        # Second consumption: returns context, decrements to 0 and clears
        res2 = gemini_module.consume_pending_context(key, "TestAuthor")
        self.assertEqual(len(res2), 1)
        self.assertFalse(gemini_module.has_pending_context(key))
        
        # Third consumption: returns empty list
        res3 = gemini_module.consume_pending_context(key, "TestAuthor")
        self.assertEqual(res3, [])


class TestContextKeyResolution(unittest.TestCase):
    """Unit tests for context and interaction key resolution."""

    def test_get_settings_key_alias(self):
        self.assertIs(gemini_module.get_settings_key, gemini_module.get_history_key)

    def test_get_interaction_context_key_thread(self):
        interaction = MagicMock()
        interaction.channel.id = 55555
        interaction.user.id = 999
        interaction.user.mention = "<@999>"
        with patch.object(gemini_module, "tracked_threads", {55555}):
            key, scope_msg, is_shared = gemini_module.get_interaction_context_key(interaction)
            self.assertEqual(key, ("thread", 55555))
            self.assertEqual(scope_msg, "this thread")
            self.assertTrue(is_shared)

    def test_get_interaction_context_key_dm(self):
        import discord
        interaction = MagicMock()
        interaction.channel = MagicMock(spec=discord.DMChannel)
        interaction.channel.id = 12345
        interaction.user.id = 999
        interaction.user.mention = "<@999>"
        with patch.object(gemini_module, "tracked_threads", set()):
            key, scope_msg, is_shared = gemini_module.get_interaction_context_key(interaction)
            self.assertEqual(key, ("dm", 999))
            self.assertEqual(scope_msg, "your DMs")
            self.assertFalse(is_shared)

    def test_get_interaction_context_key_tracked_channel(self):
        interaction = MagicMock()
        interaction.channel.id = 1001
        interaction.user.id = 999
        interaction.user.mention = "<@999>"
        with patch.object(gemini_module, "tracked_threads", set()):
            key, scope_msg, is_shared = gemini_module.get_interaction_context_key(interaction)
            self.assertEqual(key, ("tracked", 999))
            self.assertIn("in this tracked channel", scope_msg)
            self.assertFalse(is_shared)

    def test_get_interaction_context_key_mention(self):
        interaction = MagicMock()
        interaction.channel.id = 99999
        interaction.user.id = 999
        interaction.user.mention = "<@999>"
        with patch.object(gemini_module, "tracked_threads", set()):
            key, scope_msg, is_shared = gemini_module.get_interaction_context_key(interaction)
            self.assertEqual(key, ("mention", 999))
            self.assertIn("for @mentions", scope_msg)
            self.assertFalse(is_shared)


class TestGenerateResponseWithText(unittest.TestCase):
    """Dynamic tests for text generation and error formatting."""

    def setUp(self):
        self.settings = {"text_model": _default_text_model, "thinking_level": "minimal"}

    def test_generate_text_success_with_latex_conversion(self):
        response = _make_response("The answer is $x^2 + y^2 = z^2$.")
        async def _mock_execute(func, *args, **kwargs):
            return response

        with patch.object(gemini_module, "execute_with_retry", side_effect=_mock_execute):
            result = run(gemini_module.generate_response_with_text("Calculate", self.settings))
        self.assertIn("x² + y² = z²", result)

    def test_empty_response_fallback(self):
        response = _make_response("")
        response.parts = []
        async def _mock_execute(func, *args, **kwargs):
            return response

        with patch.object(gemini_module, "execute_with_retry", side_effect=_mock_execute):
            result = run(gemini_module.generate_response_with_text("Hello", self.settings))
        self.assertIn("empty response", result)

    def test_exception_returns_error_string(self):
        async def _raise(func, **kwargs):
            raise RuntimeError("API timeout")

        with patch.object(gemini_module, "execute_with_retry", side_effect=_raise):
            result = run(gemini_module.generate_response_with_text("Hello", self.settings))
        self.assertIn("Exception", result)
        self.assertIn("API timeout", result)


class TestWebsiteUserParts(unittest.TestCase):

    def test_url_kept_in_prompt_for_url_context(self):
        url = "https://example.com"
        cases = [
            ("", f"Summarize this URL: {url}"),
            ("What is this?", f"What is this? {url}"),
            (f"Summarize {url} please", f"Summarize {url} please"),
        ]
        for user_text, expected in cases:
            parts = gemini_module.website_user_parts(url, user_text)
            self.assertEqual(len(parts), 1)
            self.assertEqual(parts[0].text, expected)

    def test_url_tools_include_url_context(self):
        tools = gemini_module.url_tools()
        self.assertIs(tools[0], gemini_module.url_context_tool)

    def test_chat_tools_include_url_context(self):
        # Gemini reads links in normal chat natively too (no custom scraping)
        self.assertIn(gemini_module.url_context_tool, gemini_module.text_tools())


class TestMediaHandling(unittest.TestCase):

    def test_detect_mime_type(self):
        cases = [
            (("image/png", "x.png"), "image/png"),
            (("image/png; charset=binary", None), "image/png"),
            (("application/octet-stream", "clip.mp4?ex=1"), "video/mp4"),
            ((None, "photo.JPG"), "image/jpeg"),
            (("image/apng", None), "image/png"),
            (("audio/x-wav", None), "audio/wav"),
            ((None, "noext"), "application/octet-stream"),
        ]
        for args, expected in cases:
            self.assertEqual(gemini_module.detect_mime_type(*args), expected, args)

    def test_text_file_becomes_text_part(self):
        parts = run(gemini_module.media_to_parts(b"print('hi')", "text/x-python", "main.py"))
        self.assertEqual(len(parts), 1)
        self.assertIn("[File: main.py]", parts[0].text)
        self.assertIn("print('hi')", parts[0].text)

    def test_svg_is_sent_as_text(self):
        parts = run(gemini_module.media_to_parts(b"<svg></svg>", "image/svg+xml", "logo.svg"))
        self.assertIn("<svg></svg>", parts[0].text)

    def test_small_image_is_inline(self):
        parts = run(gemini_module.media_to_parts(b"\x89PNG data", "image/png", "a.png"))
        self.assertEqual(len(parts), 1)
        self.assertEqual(parts[0].mime_type, "image/png")
        self.assertEqual(parts[0].data, b"\x89PNG data")

    def test_binary_unsupported_or_empty_is_dropped(self):
        self.assertEqual(run(gemini_module.media_to_parts(b"\xff\xfe\x00\x81", "application/zip", "a.zip")), [])
        self.assertEqual(run(gemini_module.media_to_parts(b"", "image/png")), [])

    def test_large_media_uses_files_api(self):
        uploaded = gemini_module.Part(text="uploaded")
        async def _upload(data, mime_type, display_name=None):
            return uploaded
        with patch.object(gemini_module, "INLINE_DATA_LIMIT", 4), \
             patch.object(gemini_module, "_upload_to_files_api", side_effect=_upload):
            parts = run(gemini_module.media_to_parts(b"12345", "video/mp4", "big.mp4"))
        self.assertEqual(parts, [uploaded])


class TestProcessAttachments(unittest.TestCase):

    def setUp(self):
        self.settings = {"text_model": _default_text_model, "thinking_level": "minimal"}

    def test_empty_attachments(self):
        self.assertIsNone(run(gemini_module.prepare_attachment_parts([], "prompt")))

    def test_mixed_attachments_image_and_video(self):
        att_img = MagicMock()
        att_img.filename = "photo.jpg"
        att_img.content_type = "image/jpeg"

        att_vid = MagicMock()
        att_vid.filename = "clip.mp4"
        att_vid.content_type = "video/mp4"

        img_part = gemini_module.Part(text="IMG")
        vid_part = gemini_module.Part.from_uri(file_uri="files/clip-uri", mime_type="video/mp4")

        async def _mock_download(att, session):
            return (b"img", "image/jpeg") if "photo" in att.filename else (b"vid", "video/mp4")

        async def _mock_to_parts(data, mime, filename=None, inline_budget=None):
            return [img_part] if mime.startswith("image/") else [vid_part]

        captured = {}
        async def _mock_generate(contents, settings, *args, **kwargs):
            captured["contents"] = contents
            return "I see an image and a video!"

        with patch.object(gemini_module, "download_attachment", side_effect=_mock_download), \
             patch.object(gemini_module, "media_to_parts", side_effect=_mock_to_parts):
            user_parts = run(gemini_module.prepare_attachment_parts([att_img, att_vid], "Analyze both"))
        with patch.object(gemini_module, "_generate_response", side_effect=_mock_generate):
            resp_text = run(gemini_module.respond_to_user_parts(user_parts, self.settings))

        self.assertEqual(resp_text, "I see an image and a video!")
        self.assertIn("[Attachments: photo.jpg, clip.mp4]", user_parts[0].text)
        self.assertIn("Analyze both", user_parts[0].text)
        self.assertEqual(user_parts[1:], [img_part, vid_part])
        # The request sends exactly what history stores
        self.assertEqual(captured["contents"][-1].parts, user_parts)

    def test_unreadable_attachment_is_skipped(self):
        good = MagicMock(filename="notes.txt", content_type="text/plain")
        bad = MagicMock(filename="broken.bin", content_type="application/octet-stream")
        async def _mock_download(att, session):
            return (b"hello", "text/plain") if att is good else (None, None)

        with patch.object(gemini_module, "download_attachment", side_effect=_mock_download):
            parts = run(gemini_module.prepare_attachment_parts([good, bad], ""))
        self.assertIn("[Attachments: notes.txt]", parts[0].text)
        self.assertIn("Summarize this document.", parts[0].text)
        self.assertEqual(len(parts), 2)
        self.assertIn("hello", parts[1].text)

    def test_attachments_share_one_inline_budget(self):
        atts = [MagicMock(filename=f"v{i}.mp4", content_type="video/mp4") for i in range(3)]
        uploaded = []

        async def _mock_download(att, session):
            return (b"x" * 10, "video/mp4")

        async def _upload(data, mime_type, display_name=None):
            uploaded.append(display_name)
            return gemini_module.Part.from_uri(file_uri=f"files/{display_name}", mime_type=mime_type)

        with patch.object(gemini_module, "INLINE_REQUEST_BUDGET", 25), \
             patch.object(gemini_module, "download_attachment", side_effect=_mock_download), \
             patch.object(gemini_module, "_upload_to_files_api", side_effect=_upload):
            parts = run(gemini_module.prepare_attachment_parts(atts, "compare"))
        self.assertEqual(len(parts), 4)
        self.assertEqual(uploaded, ["v2.mp4"])  # first two fit inline (20 bytes), third is uploaded

    def test_files_api_request_is_pinned_to_uploading_key(self):
        gemini_module._file_key_owner["files/abc"] = 1
        part = gemini_module.Part.from_uri(file_uri="files/abc", mime_type="video/mp4")
        content = gemini_module.Content(role="user", parts=[gemini_module.Part(text="hi"), part])
        self.assertEqual(gemini_module._uploader_key_for(content), 1)
        self.assertIsNone(gemini_module._uploader_key_for(gemini_module.Content(parts=[gemini_module.Part(text="x")])))
        # An upload from an earlier turn that is still in the request pins the key too
        later = gemini_module.Content(role="user", parts=[gemini_module.Part(text="and now?")])
        self.assertEqual(gemini_module._uploader_key_for([content, later]), 1)

        seen = []
        async def _call(client):
            seen.append(client)
            if len(seen) == 1:
                raise Exception("429 RESOURCE_EXHAUSTED")
            return "ok"
        before = gemini_module.api_key_manager.current_index
        with patch("asyncio.sleep", return_value=None), \
             patch.object(gemini_module.api_key_manager, "client_at", side_effect=lambda i: f"client{i}"):
            self.assertEqual(run(gemini_module.execute_with_retry(_call, pin_key_index=1)), "ok")
        self.assertEqual(seen, ["client1", "client1"])
        self.assertEqual(gemini_module.api_key_manager.current_index, before)

    def test_strip_expired_file_parts(self):
        file_part = gemini_module.Part.from_uri(file_uri="files/expired-uri", mime_type="image/png")
        text_part = gemini_module.Part(text="Hello world")
        old_content = gemini_module.Content(role="user", parts=[text_part, file_part])
        current_content = gemini_module.Content(role="user", parts=[gemini_module.Part(text="current")])
        
        sanitized = gemini_module._strip_expired_file_parts([old_content, current_content])
        self.assertEqual(len(sanitized), 2)
        self.assertEqual(len(sanitized[0].parts), 2)
        self.assertEqual(sanitized[0].parts[0].text, "Hello world")
        self.assertIn("expired or unavailable", sanitized[0].parts[1].text)
        self.assertEqual(sanitized[1].parts[0].text, "current")

    def test_prune_media_parts_by_ttl_retains_recent(self):
        file_part = gemini_module.Part.from_uri(file_uri="files/photo-uri", mime_type="image/png")
        text_part = gemini_module.Part(text="Check this photo")
        user1 = gemini_module.Content(role="user", parts=[text_part, file_part])
        model1 = gemini_module.Content(role="model", parts=[gemini_module.Part(text="Nice photo!")])
        user2 = gemini_module.Content(role="user", parts=[gemini_module.Part(text="What else?")])
        
        contents = [user1, model1, user2]
        pruned = gemini_module.prune_media_parts_by_ttl(contents, max_media_turns=3)
        self.assertEqual(len(pruned), 3)
        self.assertEqual(len(pruned[0].parts), 2)
        self.assertEqual(pruned[0].parts[1].file_data.file_uri, "files/photo-uri")

    def test_prune_media_parts_by_ttl_prunes_old_dynamically(self):
        for max_turns in [1, 2, 3]:
            user_contents = []
            for i in range(max_turns + 3):
                f_part = gemini_module.Part.from_uri(file_uri=f"files/item-{i}", mime_type="image/png")
                t_part = gemini_module.Part(text=f"Turn {i}")
                user_contents.append(gemini_module.Content(role="user", parts=[t_part, f_part]))
                user_contents.append(gemini_module.Content(role="model", parts=[gemini_module.Part(text=f"Ans {i}")]))

            pruned = gemini_module.prune_media_parts_by_ttl(user_contents, max_media_turns=max_turns)
            
            # The earliest turn should have its media stripped and notice injected
            self.assertEqual(len(pruned[0].parts), 1)
            self.assertIn("Turn 0", pruned[0].parts[0].text)
            self.assertIn("pruned from your active memory", pruned[0].parts[0].text)
            
            # The most recent user turn (last user turn in array) should preserve its media
            last_user_turn = [c for c in pruned if c.role == "user"][-1]
            self.assertEqual(len(last_user_turn.parts), 2)

    def test_prune_media_parts_by_ttl_exact_turn_boundary(self):
        # 4 user turns with max_media_turns=3 -> turn 0 (oldest) pruned, turns 1, 2, 3 retain media
        user_contents = []
        for i in range(4):
            f_part = gemini_module.Part.from_uri(file_uri=f"files/item-{i}", mime_type="image/png")
            t_part = gemini_module.Part(text=f"Turn {i}")
            user_contents.append(gemini_module.Content(role="user", parts=[t_part, f_part]))
            user_contents.append(gemini_module.Content(role="model", parts=[gemini_module.Part(text=f"Ans {i}")]))

        pruned = gemini_module.prune_media_parts_by_ttl(user_contents, max_media_turns=3)
        # Turn 0 pruned
        self.assertEqual(len(pruned[0].parts), 1)
        self.assertIn("pruned from your active memory", pruned[0].parts[0].text)
        # Turns 1, 2, 3 kept
        user_turns = [c for c in pruned if c.role == "user"]
        self.assertEqual(len(user_turns[1].parts), 2)
        self.assertEqual(len(user_turns[2].parts), 2)
        self.assertEqual(len(user_turns[3].parts), 2)

    def test_strip_invalid_inline_data(self):
        # Invalid inline data (e.g. text/html) should be sanitized to placeholder
        bad_part = gemini_module.Part(inline_data={"mime_type": "text/html", "data": b"<h1>test</h1>"})
        content = gemini_module.Content(role="user", parts=[bad_part])
        sanitized = gemini_module._strip_expired_file_parts([content])
        self.assertEqual(len(sanitized), 1)
        self.assertIn("expired or unavailable", sanitized[0].parts[0].text)


class TestYouTubeUserParts(unittest.TestCase):

    def setUp(self):
        self.settings = {"text_model": _default_text_model}

    def test_youtube_user_parts(self):
        test_cases = [
            ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "Summarize https://www.youtube.com/watch?v=dQw4w9WgXcQ", "Summarize"),
            ("https://youtu.be/abcdef12345", "What is happening here? https://youtu.be/abcdef12345", "What is happening here?"),
            ("https://www.youtube.com/shorts/xyz987", "https://www.youtube.com/shorts/xyz987", "Summarize this URL:"),
        ]
        for url, input_text, expected_prompt in test_cases:
            parts = gemini_module.youtube_user_parts(url, input_text)
            self.assertEqual(len(parts), 2)
            self.assertEqual(parts[0].file_data.file_uri, url)
            self.assertEqual(parts[0].mime_type, "video/*")
            self.assertEqual(parts[1].text, expected_prompt)


class TestImageGeneration(unittest.TestCase):

    def _run_with_response(self, parts, **kwargs):
        response = MagicMock()
        response.candidates = [MagicMock()]
        response.candidates[0].content.parts = parts
        captured = {}

        async def _mock_execute(func, hedge_delay=None):
            client = MagicMock()
            async def _generate(model=None, contents=None, config=None):
                captured.update(model=model, contents=contents)
                return response
            client.aio.models.generate_content = _generate
            return await func(client)

        types_mod.GenerateContentConfig.reset_mock()
        types_mod.ImageConfig.reset_mock()
        types_mod.HttpOptions.reset_mock()
        with patch.object(gemini_module, "execute_with_retry", side_effect=_mock_execute):
            result = run(gemini_module.generate_or_edit_image("a cat", **kwargs))
        return result, captured

    def _image_part(self, data, mime="image/png", thought=False):
        return gemini_module.Part(text=None, thought=thought, inline_data=MagicMock(data=data, mime_type=mime))

    def test_collects_all_images_and_skips_thoughts(self):
        parts = [
            self._image_part(b"draft", thought=True),
            self._image_part(b"one"),
            self._image_part(b"two", "image/jpeg"),
            gemini_module.Part(text="Here you go", thought=False, inline_data=None),
        ]
        (text, images), captured = self._run_with_response(parts, image_model="gemini-nano-banana-3")
        self.assertEqual(images, [(b"one", "image/png"), (b"two", "image/jpeg")])
        self.assertEqual(text, "Here you go")
        self.assertEqual(captured["model"], "gemini-nano-banana-3")

    def test_masked_edit_marks_base_and_mask_and_uses_v1beta(self):
        (_, _), captured = self._run_with_response(
            [self._image_part(b"out")],
            images=[(b"base", "image/png")],
            mask=(b"mask", "image/png"),
            image_model="gemini-nano-banana-3",
        )
        request_parts = captured["contents"][0].parts
        self.assertEqual(len(request_parts), 3)  # base image, mask, prompt
        self.assertIsNotNone(request_parts[0].image_metadata)
        self.assertIsNotNone(request_parts[1].image_metadata)
        types_mod.ImageMetadata.assert_any_call(reference_type="BASE_IMAGE")
        types_mod.ImageMetadata.assert_any_call(reference_type="MASK")
        self.assertEqual(request_parts[-1].text, "a cat")
        types_mod.HttpOptions.assert_called_once()
        self.assertEqual(types_mod.HttpOptions.call_args.kwargs["api_version"], "v1beta")

    def test_edit_keeps_input_aspect_ratio(self):
        self._run_with_response([self._image_part(b"out")], images=[(b"base", "image/png")])
        image_config_kwargs = types_mod.ImageConfig.call_args.kwargs if types_mod.ImageConfig.called else {}
        self.assertNotIn("aspect_ratio", image_config_kwargs)
        types_mod.HttpOptions.assert_not_called()

    def test_new_image_uses_default_ratio_and_transparency(self):
        self._run_with_response([self._image_part(b"out")], transparent=True, image_size="2K")
        kwargs = types_mod.ImageConfig.call_args.kwargs
        self.assertEqual(kwargs["aspect_ratio"], "1:1")
        self.assertEqual(kwargs["image_size"], "2K")
        self.assertEqual(kwargs["background"], "TRANSPARENT")
        self.assertEqual(kwargs["output_mime_type"], "image/png")

    def test_free_tier_error_message(self):
        async def _raise(func, hedge_delay=None):
            raise Exception("429 This model is not available on the free tier")
        with patch.object(gemini_module, "execute_with_retry", side_effect=_raise):
            text, images = run(gemini_module.generate_or_edit_image("a cat"))
        self.assertIn("paid Gemini API key", text)
        self.assertEqual(images, [])


def tearDownModule():
    # utils.gemini was imported against the stubs above; drop it so later test modules import the real one.
    sys.modules.pop("utils.gemini", None)
    for name, value in original_modules.items():
        if value is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = value


if __name__ == "__main__":
    unittest.main()
