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

    def test_enrollment_retry_reuses_persisted_secret(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            with patch.object(agent,'ROOT',root),patch.object(agent,'STATE',root/'state.json'),patch.object(agent,'ID','a'*32),patch.object(agent,'SERVER','https://example.org'),patch.object(agent.os,'sync',create=True):
                with patch.object(agent,'http_json',side_effect=OSError('lost response')):
                    with self.assertRaises(OSError):
                        agent.enroll()
                pending=json.loads((root/'enrollment-pending.json').read_text())
                def respond(url, state, method, payload):
                    self.assertEqual(payload['enrollment_secret'],pending['secret'])
                    return dict(id=agent.ID,secret=pending['secret'])
                with patch.object(agent,'http_json',side_effect=respond):
                    agent.enroll()
                self.assertFalse((root/'enrollment-pending.json').exists())
                self.assertEqual(json.loads((root/'state.json').read_text())['secret'],pending['secret'])
