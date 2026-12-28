"""Missing LV2 pack check. These tests do not touch the sound path or the real plugins."""

import tempfile
import unittest
from pathlib import Path

from gstone_light_eq.chain import BASS_URI, COMPRESSOR_URI, LIMITER_URI
from gstone_light_eq.plugins import BOTH_MISSING, find_missing_packs, packs_message, with_pack_hint


class PluginTests(unittest.TestCase):
    def test_listing_with_every_uri_is_complete(self):
        listing = [BASS_URI, COMPRESSOR_URI, LIMITER_URI]
        self.assertEqual(find_missing_packs(listing=listing), [])

    def test_listing_missing_calf(self):
        missing = find_missing_packs(listing=[COMPRESSOR_URI, LIMITER_URI])
        self.assertEqual(missing, ["Calf"])
        self.assertIn("Calf", packs_message(missing))

    def test_listing_missing_one_lsp_plugin_is_the_lsp_pack(self):
        self.assertEqual(find_missing_packs(listing=[BASS_URI, COMPRESSOR_URI]), ["LSP"])

    def test_empty_folder_names_both_packs(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = find_missing_packs(roots=[Path(tmp)])
        self.assertEqual(missing, ["Calf", "LSP"])
        self.assertEqual(packs_message(missing), BOTH_MISSING)

    def test_folder_scan_names_only_the_missing_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = root / "calf.lv2"
            bundle.mkdir()
            (bundle / "manifest.ttl").write_text(f"<{BASS_URI}> a lv2:Plugin .\n", encoding="utf-8")
            missing = find_missing_packs(roots=[root])
        self.assertEqual(missing, ["LSP"])

    def test_other_start_failure_mentions_the_packs(self):
        text = with_pack_hint(
            "The gStone Sound Equaliser sink did not appear. Sound was sent back to the previous output."
        )
        self.assertIn("The gStone Sound Equaliser sink did not appear.", text)
        self.assertIn("Calf and LSP", text)
        self.assertEqual(with_pack_hint(BOTH_MISSING), BOTH_MISSING)

    def test_missing_packs_message_is_public_and_lists_install_commands(self):
        for missing in (["Calf", "LSP"], ["Calf"], ["LSP"]):
            text = packs_message(missing)
            self.assertNotIn("Ask ", text)
            self.assertIn("apt", text)
            self.assertIn("dnf", text)
            self.assertIn("pacman", text)
        both = packs_message(["Calf", "LSP"])
        self.assertIn("sudo apt install calf-plugins lsp-plugins-lv2", both)
        self.assertIn("sudo dnf install calf lsp-plugins-lv2", both)
        self.assertIn("sudo pacman -S calf lsp-plugins-lv2", both)
        self.assertNotIn("Ask ", BOTH_MISSING)


if __name__ == "__main__":
    unittest.main()
