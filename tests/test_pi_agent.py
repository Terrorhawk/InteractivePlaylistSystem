import importlib.util
import json
from pathlib import Path
import tempfile
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'raspberry-pi'))
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('pi_agent',Path(__file__).resolve().parents[1]/'raspberry-pi/agent.py')
agent=importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)

class AgentIdentityTests(unittest.TestCase):
    def test_existing_enrollment_keeps_password_after_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            state=root/'state.json'
            state.write_text(json.dumps({'secret':'existing-secret'}))
            with patch.object(agent,'ROOT',root),patch.object(agent,'STATE',state),patch.object(agent.os,'geteuid',return_value=0,create=True),patch.object(agent.subprocess,'run') as command:
                command.return_value.returncode=0
                agent.ensure_user()
                self.assertFalse(any(call.args[0][0]=='chpasswd' for call in command.call_args_list))
                self.assertFalse((root/'ssh-password').exists())

    def test_unenrolled_identity_generates_password_only_once(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.object(agent,'ROOT',root),patch.object(agent,'STATE',root/'state.json'),patch.object(agent.os,'geteuid',return_value=0,create=True),patch.object(agent.subprocess,'run') as command:
                command.return_value.returncode=0
                agent.ensure_user();agent.ensure_user()
                self.assertEqual(sum(call.args[0][0]=='chpasswd' for call in command.call_args_list),1)
                self.assertTrue((root/'ssh-password').read_text())
