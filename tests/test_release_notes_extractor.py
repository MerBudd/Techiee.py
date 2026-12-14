import importlib.util
from pathlib import Path
import sys
import unittest

# Dynamic import of .github/scripts/extract_release_notes.py
script_path = Path(__file__).parent.parent / ".github" / "scripts" / "extract_release_notes.py"
spec = importlib.util.spec_from_file_location("extract_release_notes", script_path)
extractor = importlib.util.module_from_spec(spec)
sys.modules["extract_release_notes"] = extractor
spec.loader.exec_module(extractor)


def build_dynamic_changelog(releases: list[dict]) -> str:
    """Helper to dynamically generate a changelog markdown string."""
    lines = ["# Changelog\n"]
    for r in releases:
        tag_str = f" ({r['tag']})" if r.get("tag") else ""
        date_str = f" - {r['date']}" if r.get("date") else ""
        lines.append(f"## [{r['version']}]{date_str}{tag_str}\n")
        lines.append(f"### {r.get('section', 'Added')}")
        lines.append(f"- {r.get('body', 'Sample change description')}\n")
        lines.append("---\n")
    return "\n".join(lines)


class TestReleaseNotesExtractor(unittest.TestCase):
    """Tests for .github/scripts/extract_release_notes.py with dynamic fixtures."""

    def test_dynamic_versions_parsing(self):
        test_releases = [
            {"version": "4.2.0-rc.1", "date": "2026-05-10", "tag": "Release Candidate", "body": "Feature RC1"},
            {"version": "4.1.0", "date": "2026-04-15", "tag": None, "body": "Stable Feature 4.1"},
            {"version": "4.0.0-beta.2", "date": "2026-03-01", "tag": "Beta", "body": "Beta 2 change"},
            {"version": "3.9.5", "date": "2026-01-20", "tag": None, "body": "Bug fix 3.9.5"},
        ]
        changelog = build_dynamic_changelog(test_releases)

        # Test latest/first extraction
        latest = extractor.parse_changelog(changelog)
        self.assertEqual(latest.raw_version, "4.2.0-rc.1")
        self.assertEqual(latest.tag_name, "v4.2.0-rc.1")
        self.assertTrue(latest.is_prerelease)
        self.assertIn("Feature RC1", latest.body)
        self.assertNotIn("Stable Feature 4.1", latest.body)

        # Test querying each individual version dynamically
        for r in test_releases:
            rel = extractor.parse_changelog(changelog, target_version=r["version"])
            self.assertEqual(rel.raw_version, r["version"])
            self.assertEqual(rel.tag_name, f"v{r['version']}")
            self.assertIn(r["body"], rel.body)
            is_pre = bool(r.get("tag")) or ("-" in r["version"])
            self.assertEqual(rel.is_prerelease, is_pre)

            # Also test querying with 'v' prefix
            rel_v = extractor.parse_changelog(changelog, target_version=f"v{r['version']}")
            self.assertEqual(rel_v.raw_version, r["version"])

    def test_parse_non_existent_version(self):
        changelog = build_dynamic_changelog([{"version": "1.0.0", "date": "2026-01-01"}])
        with self.assertRaises(ValueError) as ctx:
            extractor.parse_changelog(changelog, target_version="99.99.99")
        self.assertIn("Version '99.99.99' not found", str(ctx.exception))

    def test_format_release_markdown_contains_branding(self):
        sample = build_dynamic_changelog([
            {"version": "2.10.0", "date": "2026-03-14", "body": "New dynamic engine support"}
        ])
        release = extractor.parse_changelog(sample, target_version="2.10.0")
        md = extractor.format_release_markdown(release, repo="MerBudd/Techiee.py-Private", branch="priv-beta")
        self.assertIn("https://github.com/MerBudd/Techiee.py-Private/raw/priv-beta/assets/Techiee-light.png", md)
        self.assertIn("https://github.com/MerBudd/Techiee.py-Private/raw/priv-beta/assets/Techiee-dark.png", md)
        self.assertIn("<picture>", md)
        self.assertIn("(prefers-color-scheme: dark)", md)
        self.assertIn("(prefers-color-scheme: light)", md)
        self.assertIn("🚀 Stable Release", md)
        self.assertIn("New dynamic engine support", md)
        self.assertIn("https://github.com/MerBudd/Techiee.py-Private/blob/priv-beta/SETUP.md", md)
        self.assertIn("https://github.com/MerBudd/Techiee.py-Private/blob/priv-beta/CHANGELOG.md", md)

    def test_prerelease_override(self):
        sample = build_dynamic_changelog([
            {"version": "3.0.0", "date": "2026-08-18", "body": "Stable release notes"}
        ])
        # Default is stable (False)
        rel_default = extractor.parse_changelog(sample)
        self.assertFalse(rel_default.is_prerelease)

        # Forced to pre-release
        rel_pre = extractor.parse_changelog(sample, is_prerelease_override=True)
        self.assertTrue(rel_pre.is_prerelease)
        md_pre = extractor.format_release_markdown(rel_pre)
        self.assertIn("🧪 Pre-release (Experimental)", md_pre)
        self.assertNotIn("🚀 Stable Release", md_pre)

        # Force prerelease version to stable
        sample_beta = build_dynamic_changelog([
            {"version": "3.0.0-beta.1", "date": "2026-08-18", "body": "Beta notes"}
        ])
        rel_stable = extractor.parse_changelog(sample_beta, is_prerelease_override=False)
        self.assertFalse(rel_stable.is_prerelease)
        md_stable = extractor.format_release_markdown(rel_stable)
        self.assertIn("🚀 Stable Release", md_stable)

    def test_title_override(self):
        sample = build_dynamic_changelog([
            {"version": "3.0.0", "date": "2026-08-18", "body": "Custom title test"}
        ])
        rel = extractor.parse_changelog(sample, title_override="Techiee v3.0 - Grand Launch Edition")
        self.assertEqual(rel.title, "Techiee v3.0 - Grand Launch Edition")
        md = extractor.format_release_markdown(rel)
        self.assertIn("# Techiee v3.0 - Grand Launch Edition", md)

    def test_real_changelog_parses_successfully(self):
        changelog_file = Path(__file__).parent.parent / "CHANGELOG.md"
        content = changelog_file.read_text(encoding="utf-8")
        release = extractor.parse_changelog(content)
        self.assertTrue(len(release.raw_version) > 0)
        self.assertTrue(len(release.body) > 0)
        self.assertTrue(release.tag_name.startswith("v"))


if __name__ == "__main__":
    unittest.main()


