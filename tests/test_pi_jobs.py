import importlib.util
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch, Mock
import types

spec = importlib.util.spec_from_file_location('pi_jobs', Path(__file__).resolve().parents[1]/'raspberry-pi/jobs.py')
jobs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jobs)

class PiJobTests(unittest.TestCase):
    def test_os_upgrade_stays_running_until_reboot_verification(self):
        reports = []
        commands = []
        def execute(args, **kwargs):
            commands.append(args)
            if 'full-upgrade' in args:
                self.assertEqual(reports[-1][1], 'running')
        overlay=types.SimpleNamespace(prepare_plain_reboot=Mock())
        with patch.dict('sys.modules',{'overlay_update':overlay}), patch.object(jobs, 'progress', side_effect=lambda *args: reports.append(args)), patch.object(Path, 'unlink'):
            result=jobs.run({'id':'test','type':'os_update'}, execute=execute)
        self.assertEqual(result,'deferred')
        self.assertEqual(reports[-1][1], 'running')
        overlay.prepare_plain_reboot.assert_called_once()
        self.assertFalse(any('/sbin/shutdown' in args for args in commands))

    def test_os_upgrade_failure_does_not_reboot(self):
        reports = []
        commands = []
        def execute(args, **kwargs):
            commands.append(args)
            raise subprocess.CalledProcessError(1, args)
        with patch.object(jobs, 'progress', side_effect=lambda *args: reports.append(args)):
            jobs.run({'id':'test','type':'os_update'}, execute=execute)
        self.assertEqual(reports[-1][1], 'failed')
        self.assertFalse(any('/sbin/shutdown' in args for args in commands))

    def test_reboot_schedules_fifteen_seconds(self):
        reports=[]
        commands=[]
        with patch.object(jobs, 'progress', side_effect=lambda *args: reports.append(args)):
            jobs.run({'id':'test','type':'reboot'}, execute=lambda args,**kwargs:commands.append(args))
        self.assertIn('--on-active=15s',commands[-1])
        self.assertEqual(reports[-1][1],'succeeded')
        self.assertIn('15 seconden',reports[-1][2])

    def test_shutdown_schedules_halt_in_fifteen_seconds(self):
        reports=[];commands=[]
        with patch.object(jobs, 'progress', side_effect=lambda *args: reports.append(args)):
            jobs.run({'id':'test','type':'shutdown'}, execute=lambda args,**kwargs:commands.append(args))
        self.assertIn('--on-active=15s',commands[-1])
        self.assertEqual(commands[-1][-3:], ['/sbin/shutdown','-h','now'])
        self.assertEqual(reports[-1][1],'succeeded')
        self.assertIn('15 seconden',reports[-1][2])

    def test_software_waits_for_installer_and_redacts_failure(self):
        reports = []
        def execute(args, **kwargs):
            self.assertEqual(reports[-1][1], 'running')
            raise subprocess.CalledProcessError(1, ['secret-password'])
        with patch.dict('os.environ', SERVER_URL='https://example.test'), patch.object(jobs, 'progress', side_effect=lambda *args: reports.append(args)):
            jobs.run({'id':'test','type':'software_update','installer':'/test/install.sh'}, execute=execute)
        self.assertEqual(reports[-1][1], 'failed')
        self.assertNotIn('secret-password', reports[-1][2])
