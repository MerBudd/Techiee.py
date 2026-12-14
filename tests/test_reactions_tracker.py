import unittest
from unittest.mock import patch

from cogs.reactions import ResponseTracker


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


if __name__ == "__main__":
    unittest.main()
