import tempfile
from pathlib import Path
import unittest
from container_release import check_version, select_alpha_push, select_release


class ReleaseSelectionTests(unittest.TestCase):
    def setUp(self):
        self.releases = [
            dict(tag_name="v0.2.20-alpha5", published_at="2026-12-05", draft=False),
            dict(tag_name="v0.2.21-alpha2", published_at="2026-12-11", draft=True),
            dict(tag_name="unversioned", published_at="2026-12-12", draft=False),
        ]

    def test_bootstrap_uses_published_version_not_main_or_draft(self):
        self.assertEqual(select_release({}, self.releases), ("v0.2.20-alpha5", "0.2.20-alpha5"))

    def test_explicit_tag_must_be_a_published_release(self):
        for requested in ("main", "v0.2.21-alpha2", "v9.0.0", "../../main"):
            with self.subTest(requested=requested), self.assertRaises(ValueError):
                select_release({}, self.releases, requested)

    def test_release_event_uses_its_own_tag(self):
        releases = self.releases + [dict(tag_name="v0.2.22-alpha1", published_at="2026-12-13", draft=False)]
        self.assertEqual(select_release({"release": self.releases[0]}, releases)[1], "0.2.20-alpha5")

    def test_version_mismatch_is_rejected_without_importing_source(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "release_info.py"
            path.write_text("raise RuntimeError('Do not import')\nVERSION='0.2.20-alpha5'\n", encoding="utf-8")
            check_version(path, "0.2.20-alpha5")
            with self.assertRaises(ValueError):
                check_version(path, "0.2.21-alpha2")

    def test_alpha_push_requires_main_exact_commit_and_alpha_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "release_info.py"
            path.write_text("VERSION='0.2.21-alpha3'\n", encoding="utf-8")
            event = dict(ref="refs/heads/main", after="a" * 40)
            self.assertEqual(select_alpha_push(event, path), ("a" * 40, "0.2.21-alpha3"))
            for bad in [dict(ref="refs/heads/other", after="a" * 40), dict(ref="refs/heads/main", after="main")]:
                with self.assertRaises(ValueError):
                    select_alpha_push(bad, path)
            path.write_text("VERSION='0.2.21'\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                select_alpha_push(event, path)


if __name__ == "__main__":
    unittest.main()
