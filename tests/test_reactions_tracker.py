import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from cogs.reactions import Reactions, ResponseTracker


class TestResponseTracker(unittest.TestCase):
    def test_callbacks_capped_but_responses_kept(self):
        tracker = ResponseTracker(max_size=10, max_callbacks=2, callback_ttl=3600)
        for i in range(4):
            tracker.track(i, author_id=1, original_message=None, regenerate_callback=f"cb{i}")
        self.assertIsNone(tracker.get(0)["regenerate_callback"])
        self.assertIsNone(tracker.get(1)["regenerate_callback"])
        self.assertEqual(tracker.get(3)["regenerate_callback"], "cb3")
        self.assertEqual(tracker.get(0)["author_id"], 1)  # delete still works

    def test_callbacks_expire_after_ttl(self):
        tracker = ResponseTracker(max_callbacks=10, callback_ttl=60)
        with patch("cogs.reactions.time.monotonic", return_value=1000.0):
            tracker.track(1, author_id=1, original_message=None, regenerate_callback="cb")
        with patch("cogs.reactions.time.monotonic", return_value=1030.0):
            self.assertEqual(tracker.get(1)["regenerate_callback"], "cb")
        with patch("cogs.reactions.time.monotonic", return_value=1061.0):
            self.assertIsNone(tracker.get(1)["regenerate_callback"])
            self.assertEqual(len(tracker._callbacks), 0)

    def test_response_eviction_drops_callback(self):
        tracker = ResponseTracker(max_size=1, max_callbacks=10)
        tracker.track(1, author_id=1, original_message=None, regenerate_callback="cb1")
        tracker.track(2, author_id=1, original_message=None, regenerate_callback="cb2")
        self.assertIsNone(tracker.get(1))
        self.assertNotIn(1, tracker._callbacks)


class TestReactionHistoryUpdates(unittest.TestCase):
    """🗑️/🔄 must change the exact reply they were used on, never another one."""

    def setUp(self):
        import utils.gemini as gemini
        self.gemini = gemini
        self.key = ("test", 1)
        self.old_reply = MagicMock(role="model")
        self.new_reply = MagicMock(role="model")
        self.history = [MagicMock(role="user"), self.old_reply, MagicMock(role="user"), self.new_reply]
        gemini.message_history[self.key] = self.history
        self.channel = MagicMock()
        self.channel.get_partial_message.return_value.delete = AsyncMock()
        self.message = MagicMock(id=99, channel=self.channel)

    def tearDown(self):
        self.gemini.message_history.pop(self.key, None)

    def _info(self, entry):
        return {"author_id": 1, "original_message": MagicMock(), "all_message_ids": [99],
                "history_key": self.key, "history_entry": entry, "regenerate_callback": None}

    def test_delete_removes_only_that_reply(self):
        asyncio.run(Reactions(MagicMock())._handle_delete(self.message, self._info(self.old_reply)))
        self.assertNotIn(self.old_reply, self.history)
        self.assertIn(self.new_reply, self.history)

    def test_delete_of_unstored_reply_keeps_history(self):
        # Error replies are never stored, so deleting one must not remove a real answer
        asyncio.run(Reactions(MagicMock())._handle_delete(self.message, self._info(None)))
        self.assertEqual(len(self.history), 4)


if __name__ == "__main__":
    unittest.main()
