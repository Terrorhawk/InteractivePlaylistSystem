import ast
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT=Path(__file__).resolve().parents[1]
from build_release import build_release, FILES

class DistributionTests(unittest.TestCase):
    def test_archive_has_all_sources_and_no_local_state(self):
        with tempfile.TemporaryDirectory() as folder:
            path=build_release(Path(folder)/'review.zip')
            with zipfile.ZipFile(path) as archive:
                self.assertEqual(set(archive.namelist()),set(FILES))
                self.assertIsNone(archive.testzip())
                self.assertFalse(any('__pycache__' in name or name.endswith('.zip') or name=='.env' for name in archive.namelist()))
                self.assertIn('event_store.py',archive.namelist())
                self.assertIn('raspberry-pi/jobs.py',archive.namelist())
                self.assertIn('templates/monitor_script.js',archive.namelist())

    def test_docker_copies_every_top_level_module(self):
        docker=(ROOT/'Dockerfile').read_text(encoding='utf-8')
        for name in FILES:
            if '/' not in name and name.endswith('.py') and name!='build_release.py':
                self.assertIn(name,docker)
                self.assertIn('!'+name,(ROOT/'.dockerignore').read_text(encoding='utf-8'))

    def test_all_python_supports_production_syntax(self):
        for name in FILES:
            if name.endswith('.py'):
                ast.parse((ROOT/name).read_text(encoding='utf-8-sig'),feature_version=(3,12))
