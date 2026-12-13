"""Overlay update state-machine checks; no real Pi commands or boot-file writes."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('pi_overlay', Path(__file__).resolve().parents[1]/'raspberry-pi/overlay_update.py')
overlay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(overlay)


class OverlayTests(unittest.TestCase):
    def test_completion_requires_active_overlay(self):
        transaction = dict(id='test',type='os_update',phase='verify',job_file='/fake/job.json')
        with patch.object(overlay,'read_json',return_value=transaction), patch.object(overlay,'overlay_active',return_value=True), patch.object(overlay,'run_jobs',return_value=0) as run:
            self.assertEqual(overlay.resume(),0)
        run.assert_called_once_with('--overlay-complete','/fake/job.json')

    def test_failed_overlay_verification_does_not_confirm_update(self):
        transaction = dict(id='test',type='os_update',phase='verify',attempts=1)
        with patch.object(overlay,'read_json',return_value=transaction), patch.object(overlay,'overlay_active',return_value=False), patch.object(overlay,'overlay_configured',return_value=True), patch.object(overlay,'fail',return_value=1) as fail, patch.object(overlay,'run_jobs') as run:
            self.assertEqual(overlay.resume(),1)
        fail.assert_called_once(); run.assert_not_called()

    def test_failed_install_keeps_recovery_state(self):
        transaction = dict(id='test',type='software_update',phase='apply',job_file='/fake/job.json')
        with patch.object(overlay,'read_json',return_value=transaction), patch.object(overlay,'overlay_configured',return_value=False), patch.object(overlay,'wait_for_route',return_value=True), patch.object(overlay,'run_jobs',return_value=1) as run, patch.object(overlay,'fail',return_value=1) as fail:
            self.assertEqual(overlay.resume(),1)
        run.assert_called_once_with('--overlay-apply','/fake/job.json'); fail.assert_called_once()

    def test_missing_network_does_not_start_install(self):
        transaction = dict(id='test',type='os_update',phase='apply',job_file='/fake/job.json')
        with patch.object(overlay,'read_json',return_value=transaction), patch.object(overlay,'overlay_configured',return_value=False), patch.object(overlay,'wait_for_route',return_value=False), patch.object(overlay,'run_jobs') as run, patch.object(overlay,'fail',return_value=1):
            self.assertEqual(overlay.resume(),1)
        run.assert_not_called()
