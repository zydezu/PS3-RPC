"""Offline tests for the chat.boysare.moe RPC payload builder (PS3-RPC)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ps3rpc.chat_rpc import build_payload  # noqa: E402


class BuildPayloadTests(unittest.TestCase):
    def test_full_activity(self):
        payload = build_payload(
            {
                "name": "Mario Kart World",
                "details": "Playing Global Race",
                "state": "Playing on Nintendo Switch 2",
                "large_image": "https://example.com/cover.jpg",
                "large_text": "Mario Kart World",
                "small_image": "https://example.com/mii.jpg",
                "small_text": "Player",
                "start": 1700000000,
            },
            90,
        )

        self.assertEqual(payload["type"], "playing")
        self.assertEqual(payload["name"], "Mario Kart World")
        self.assertEqual(payload["details"], "Playing Global Race")
        self.assertEqual(payload["state"], "Playing on Nintendo Switch 2")
        self.assertEqual(payload["expiresIn"], 90)
        self.assertEqual(
            payload["assets"],
            {
                "largeImage": "https://example.com/cover.jpg",
                "largeText": "Mario Kart World",
                "smallImage": "https://example.com/mii.jpg",
                "smallText": "Player",
            },
        )
        self.assertEqual(payload["timestamps"], {"start": 1700000000})

    def test_discord_asset_keys_are_dropped(self):
        payload = build_payload(
            {
                "name": "Game",
                "large_image": "home_menu",
                "large_text": "Home Menu",
                "small_image": None,
                "small_text": None,
            },
            30,
        )

        self.assertNotIn("assets", payload)
        self.assertNotIn("timestamps", payload)

    def test_missing_name_falls_back(self):
        payload = build_payload({}, 30)

        self.assertEqual(payload["name"], "Nintendo Switch")
        self.assertEqual(payload["expiresIn"], 30)

    def test_text_is_trimmed_and_capped(self):
        payload = build_payload({"name": "  " + "x" * 200 + "  "}, 30)

        self.assertEqual(len(payload["name"]), 128)


if __name__ == "__main__":
    unittest.main()
