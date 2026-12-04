import unittest
from unittest.mock import patch

from collectors.availability_changes import fetch_availability_changes


RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>Tip-Off Status</title>
<item><title>Unofficial Player A · Team U — out via Local News</title>
<description>&lt;p&gt;Reported out for tonight.&lt;/p&gt;</description>
<link>https://example.com/report</link><pubDate>Thu, 03 Dec 2026 20:00:00 GMT</pubDate></item>
<item><title>Conference report changed · Team B</title>
<description>Available status posted Dec 3, 7:00 PM PT.</description>
<link>https://example.com/conference</link><pubDate></pubDate></item>
</channel></rss>"""


class AvailabilityChangesTests(unittest.TestCase):
    @patch("collectors.availability_changes.get_text", return_value=RSS)
    def test_rss_items_keep_provenance_and_do_not_apply_model_adjustments(self, _mock):
        rows, meta = fetch_availability_changes()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["source_class"], "unofficial_secondary_note")
        self.assertEqual(rows[1]["source_class"], "conference_report_change_unverified")
        self.assertFalse(rows[0]["model_adjustment_applied"])
        self.assertEqual(rows[0]["source_url"], "https://example.com/report")
        self.assertIn("Reported out", rows[0]["details"])
        self.assertEqual(meta["items_returned"], 2)
        self.assertEqual(rows[1]["published_at_utc"], "2026-12-04T03:00:00+00:00")

    @patch(
        "collectors.availability_changes.get_text",
        return_value="""<rss><channel><item>
<title>#24 Lathan Sommerville (Washington): Questionable → Available</title>
<description>Washington at USC · Game Day · posted Thu Dec 3, 7:00 PM PT</description>
<link>https://example.com/games/2026-12-03-washington-at-usc/</link>
<pubDate>Thu, 03 Dec 2026 20:00:00 GMT</pubDate>
</item></channel></rss>""",
    )
    def test_extracts_player_team_and_status_from_rss_title(self, _mock):
        rows, _ = fetch_availability_changes()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["player"], "Lathan Sommerville")
        self.assertEqual(rows[0]["team"], "Washington")
        self.assertEqual(rows[0]["status"], "Questionable → Available")
        self.assertEqual(rows[0]["source_game_date"], "2026-12-03")
        self.assertEqual(rows[0]["source_class"], "conference_report_change_unverified")
        self.assertFalse(rows[0]["model_adjustment_applied"])

    @patch("collectors.availability_changes.get_text", return_value="<rss><channel></channel></rss>")
    def test_empty_feed_is_empty_not_all_clear(self, _mock):
        rows, meta = fetch_availability_changes()
        self.assertEqual(rows, [])
        self.assertEqual(meta["items_returned"], 0)

    @patch("collectors.availability_changes.get_text", return_value="<rss><item/></rss>")
    def test_malformed_feed_shape_fails_closed(self, _mock):
        with self.assertRaises(ValueError):
            fetch_availability_changes()


if __name__ == "__main__":
    unittest.main()
