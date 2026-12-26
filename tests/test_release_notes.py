import runpy
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES_FOR = runpy.run_path(str(ROOT / "packaging/release-notes.py"))["notes_for"]


class ReleaseNotesTest(unittest.TestCase):
    def setUp(self):
        self.changelog = "## [1.1.0] - 2026-12-26\n\n### Added\n\n- New dashboard.\n\n## [1.0.0]\n\n- First release.\n"
        self.spec = "Name: arc-switch\nVersion: 1.1.0\n"
        self.backend = 'VERSION = "1.1.0"\n'

    def test_extracts_only_tagged_section(self):
        notes = NOTES_FOR("v1.1.0", self.changelog, self.spec, self.backend)
        self.assertEqual(notes, "### Added\n\n- New dashboard.")

    def test_rejects_malformed_tags(self):
        for tag in ("1.1.0", "v1.1.0-rc1", "v1.1.0;echo injected"):
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, "must use"):
                NOTES_FOR(tag, self.changelog, self.spec, self.backend)

    def test_rejects_tag_package_version_mismatch(self):
        with self.assertRaisesRegex(ValueError, "must match"):
            NOTES_FOR("v1.0.0", self.changelog, self.spec, self.backend)

    def test_rejects_duplicate_changelog_headings(self):
        with self.assertRaisesRegex(ValueError, "Expected one"):
            NOTES_FOR("v1.1.0", self.changelog + "\n## [1.1.0]\n", self.spec, self.backend)


if __name__ == "__main__":
    unittest.main()
