# /// script
# requires-python = ">=3.15"
# dependencies = ["pillow==13.0.0"]
# ///

import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).parents[1]))
import sync_wiki_icons as icons


class WikiIconTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.enterContext(patch.object(icons, "ROOT", self.root))
        self.enterContext(patch("sys.stdout", new_callable=io.StringIO))
        (self.root / "assets/images").mkdir(parents=True)
        self.mapping = self.root / "mapping.json"
        self.mapping.write_bytes(icons.encode({
            "Item": {"assetPath": "assets/images/Icon.webp", "wikiFile": "File:Icon.png"}
        }))
        output = io.BytesIO()
        Image.new("RGBA", (2, 2), (0, 10, 20, 128)).save(output, format="PNG")
        self.raw = output.getvalue()
        self.info = {
            "File:Icon.png": {
                "title": "File:Icon.png", "url": "https://satisfactory.wiki.gg/images/Icon.png",
                "sha1": hashlib.sha1(self.raw).hexdigest(), "size": len(self.raw),
                "timestamp": "2026-11-16T00:00:00Z",
                "descriptionurl": "https://satisfactory.wiki.gg/wiki/File:Icon.png",
            }
        }
        self.enterContext(patch.object(icons, "image_info", return_value=(self.info, [])))

    def test_download_is_verified_archived_and_converted_with_transparency(self):
        with patch.object(icons, "download", return_value=self.raw):
            icons.sync(self.mapping, self.root / "archive")
        image_path = self.root / "assets/images/Icon.webp"
        with Image.open(image_path) as image:
            self.assertEqual(image.getpixel((0, 0)), (0, 10, 20, 128))
        manifest = icons.read_json(self.root / "archive/manifest.json")
        record = manifest["images"]["assets/images/Icon.webp"]
        self.assertEqual(record["assetSha256"], icons.digest(image_path.read_bytes()))
        original = self.root / "archive/originals" / (record["sourceSha256"] + ".png")
        self.assertEqual(original.read_bytes(), self.raw)

    def test_checksum_failure_installs_nothing(self):
        self.info["File:Icon.png"]["sha1"] = "0" * 40
        with patch.object(icons, "download", return_value=self.raw):
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                icons.sync(self.mapping, self.root / "archive")
        self.assertFalse((self.root / "archive").exists())
        self.assertFalse((self.root / "assets/images/Icon.webp").exists())

    def test_existing_icon_is_reused_without_download_or_overwrite(self):
        output = icons.convert_png(self.raw)
        target = self.root / "assets/images/Icon.webp"
        target.write_bytes(output)
        with patch.object(icons, "download") as download:
            icons.sync(self.mapping, self.root / "archive")
        download.assert_not_called()
        self.assertEqual(target.read_bytes(), output)
        manifest = icons.read_json(self.root / "archive/manifest.json")
        self.assertEqual(manifest["images"]["assets/images/Icon.webp"]["kind"], "existing")

    def test_missing_download_can_be_restored_offline(self):
        with patch.object(icons, "download", return_value=self.raw):
            icons.sync(self.mapping, self.root / "archive")
        target = self.root / "assets/images/Icon.webp"
        expected = target.read_bytes()
        target.unlink()
        with patch.object(icons, "download") as download:
            icons.restore(self.root / "archive")
        download.assert_not_called()
        self.assertEqual(target.read_bytes(), expected)

    def test_restore_refuses_changed_existing_asset(self):
        with patch.object(icons, "download", return_value=self.raw):
            icons.sync(self.mapping, self.root / "archive")
        (self.root / "assets/images/Icon.webp").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            icons.restore(self.root / "archive")

    def test_unsafe_path_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unsafe"):
            icons.validate_mapping({
                "Item": {"assetPath": "assets/images/../../outside.webp",
                         "wikiFile": "File:Icon.png"}
            })

    def test_conflicting_sources_for_shared_path_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            icons.validate_mapping({
                "A": {"assetPath": "assets/images/Icon.webp", "wikiFile": "File:A.png"},
                "B": {"assetPath": "assets/images/Icon.webp", "wikiFile": "File:B.png"},
            })


if __name__ == "__main__":
    unittest.main()
