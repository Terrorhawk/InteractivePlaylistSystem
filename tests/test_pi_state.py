import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('pi_state', Path(__file__).resolve().parents[1]/'raspberry-pi/restore_state.py')
storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storage)


class DurableStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)/'state.json'
        if hasattr(storage.os, 'sync'):
            p = patch.object(storage.os, 'sync')
            p.start()
            self.addCleanup(p.stop)

    def test_recovers_empty_primary(self):
        state = {'id':'a', 'secret':'test', 'url':'https://example.org'}
        storage.save_monitor_state(self.path, state)
        self.path.write_text('')
        self.assertEqual(storage.read_monitor_state(self.path), state)
        storage.save_monitor_state(self.path, state)
        self.assertEqual(json.loads(self.path.read_text()), state)

    def test_failed_primary_write_keeps_previous(self):
        original = {'id':'a', 'secret':'test', 'url':'old'}
        storage.save_monitor_state(self.path, original)
        write = storage.durable_write
        def fail_primary(path, data):
            if path == self.path:
                raise OSError('simulated interruption')
            write(path, data)
        with patch.object(storage, 'durable_write', side_effect=fail_primary):
            with self.assertRaises(OSError):
                storage.save_monitor_state(self.path, dict(original, url='new'))
        self.path.write_text('')
        self.assertEqual(storage.read_monitor_state(self.path), original)

    def test_unchanged_state_does_not_write(self):
        state = {'id':'a', 'secret':'test'}
        storage.save_monitor_state(self.path, state)
        with patch.object(storage, 'durable_write') as write:
            storage.save_monitor_state(self.path, state)
            write.assert_not_called()
