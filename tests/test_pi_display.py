import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('pi_display_state', root/'raspberry-pi/restore_state.py')
storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storage)


class DisplayModeTests(unittest.TestCase):
    def test_restore_valid_and_invalid_modes(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            runtime = base/'runtime'
            with patch.object(storage, 'STATE', base), patch.object(storage, 'DISPLAY_RUNTIME', runtime):
                storage.restore_display_mode()
                self.assertEqual(runtime.read_text().strip(), 'auto')
                for value in ('720p60', '1080p60', 'auto', 'invalid'):
                    (base/'display-mode').write_text(value)
                    storage.restore_display_mode()
                    self.assertEqual(runtime.read_text().strip(), value if value != 'invalid' else 'auto')

    @unittest.skipUnless(os.name == 'posix' and shutil.which('sh'), 'requires POSIX shell')
    def test_hdmi_mode_only_when_supported(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            mode = base/'mode'
            mode.write_text('720p60')
            calls = base/'calls'
            stub = base/'xrandr'
            stub.write_text('#!/bin/sh\nif [ "$1" = "--query" ]; then\n  printf "HDMI-1 connected primary\\n   1920x1080 60.00\\n   1280x720 60.00\\n"\nelse\n  printf "%s\\n" "$*" >> "$CALLS"\nfi\n')
            stub.chmod(0o755)
            env = dict(os.environ, PATH=str(base)+os.pathsep+os.environ['PATH'],
                       IPS_DISPLAY_MODE_FILE=str(mode), CALLS=str(calls))
            subprocess.run(['sh', str(root/'raspberry-pi/display-mode.sh')], env=env, check=True)
            self.assertIn('--output HDMI-1 --mode 1280x720 --rate 60', calls.read_text())
            calls.unlink()
            mode.write_text('auto')
            subprocess.run(['sh', str(root/'raspberry-pi/display-mode.sh')], env=env, check=True)
            self.assertFalse(calls.exists())
