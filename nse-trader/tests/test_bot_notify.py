import os
import unittest
from unittest import mock

from nse_trader.bot import notify


class FakeResponse:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class NotifyTests(unittest.TestCase):
    def test_skips_events_a_person_does_not_need(self):
        self.assertIsNone(notify.format_alert({"event": "approved", "id": "x"}))

    def test_formats_fill_with_fields_but_not_nested_order(self):
        title, priority, body = notify.format_alert(
            {"event": "filled", "at": "2026-12-22 10:00:00", "id": "t1", "price": 52.0, "order": {"a": 1}})
        self.assertEqual(title, "Entry filled")
        self.assertEqual(priority, "default")
        self.assertIn("price: 52.0", body)
        self.assertNotIn("order", body)

    def test_unprotected_position_is_urgent(self):
        self.assertEqual(notify.format_alert({"event": "UNPROTECTED_POSITION"})[1], "urgent")

    def test_no_topic_sends_nothing(self):
        opener = mock.Mock()
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": ""}):
            self.assertFalse(notify.send({"event": "filled"}, opener=opener))
        opener.assert_not_called()

    def test_sends_to_topic_with_title_and_priority(self):
        opener = mock.Mock(return_value=FakeResponse())
        self.assertTrue(notify.send({"event": "stop_failed", "at": "t"}, topic="my-topic", opener=opener))
        req = opener.call_args[0][0]
        self.assertEqual(req.full_url, "https://ntfy.sh/my-topic")
        self.assertEqual(req.get_header("Priority"), "urgent")

    def test_network_error_never_raises(self):
        opener = mock.Mock(side_effect=OSError("offline"))
        self.assertFalse(notify.send({"event": "exited"}, topic="t", opener=opener))


if __name__ == "__main__":
    unittest.main()
