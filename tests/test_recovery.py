"""Recovery after long stops must not break status persistence or explicit stop."""
import unittest

import test_runtime as fixtures


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.RuntimeTests()
        self.case.setUp()
        self.addCleanup(self.case.tearDown)
        self.case.app.config['PROPAGATE_EXCEPTIONS'] = False
        self.case.app.logger.disabled = True

    def stopped_overnight(self):
        case = self.case
        self.assertEqual(case.post(case.client, '/party/fallback', playlist='PLmock', action='add').status_code, 200)
        self.assertEqual(case.sync(video='', state='unknown').status_code, 200)
        self.assertEqual(case.add(fixtures.A).status_code, 200)
        first = case.command(identifier='night-start').json['command']
        self.assertEqual(case.ack(first).status_code, 200)
        self.assertEqual(case.sync(video=first['videoId']).status_code, 200)
        stop = case.command(action='stop', identifier='night-stop').json['command']
        self.assertEqual(case.ack(stop).status_code, 200)
        self.assertEqual(case.sync(video=first['videoId'], state='paused').status_code, 200)
        case.now += 8 * 60 * 60
        return first

    def restart(self):
        response = self.case.command(identifier='morning-start')
        self.assertEqual(response.status_code, 200)
        command = response.json['command']
        self.assertEqual(self.case.ack(command).status_code, 200)
        return command

    def recovery_after_stop(self, fault, state, expected_action):
        first = self.stopped_overnight()
        command = self.restart()
        self.assertNotEqual(first['videoId'], command['videoId'])
        before = self.case.client.get('/party/api/ips/v1/manage').json['status']
        self.assertEqual(before['videoId'], first['videoId'])
        payload = dict(desiredVideoId=command['videoId'], fault=fault, faultId='morning-fault')
        response = self.case.sync(video=command['videoId'], state=state, **payload)
        self.assertEqual(response.status_code, 200)
        recovery = response.json['command']
        self.assertEqual(recovery['action'], expected_action)
        if expected_action == 'load':
            self.assertEqual(recovery['videoId'], command['videoId'])
        after = self.case.client.get('/party/api/ips/v1/manage').json
        self.assertTrue(after['auto'])
        self.assertEqual(after['status']['videoId'], command['videoId'])
        self.assertEqual(after['status']['playbackState'], state)
        # Retrying the same observation must not issue another recovery command.
        retry = self.case.sync(video=command['videoId'], state=state, **payload)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(retry.json['command']['id'], recovery['id'])

    def test_stalled_after_overnight_stop_keeps_sync_and_status_working(self):
        self.recovery_after_stop('stalled', 'playing', 'resume')

    def test_not_started_after_overnight_stop_reloads_reserved_track(self):
        self.recovery_after_stop('not-started', 'unknown', 'load')

    def test_healthy_restart_after_overnight_stop_needs_no_recovery(self):
        self.stopped_overnight()
        command = self.restart()
        response = self.case.sync(video=command['videoId'], desiredVideoId=command['videoId'])
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json['command'])
        status = self.case.client.get('/party/api/ips/v1/manage').json['status']
        self.assertEqual(status['videoId'], command['videoId'])
        self.assertEqual(status['playbackState'], 'playing')

    def test_fault_after_explicit_stop_does_not_restart_playback(self):
        first = self.stopped_overnight()
        response = self.case.sync(video=first['videoId'], state='paused',
                                  desiredVideoId=first['videoId'], fault='stalled', faultId='old-fault')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json['command'])
        self.assertFalse(response.json['config']['automatic'])

    def test_invalid_fault_identifier_does_not_break_sync(self):
        self.stopped_overnight()
        command = self.restart()
        response = self.case.sync(video=command['videoId'], desiredVideoId=command['videoId'],
                                  fault='stalled', faultId='invalid fault id')
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json['command'])


if __name__ == '__main__':
    unittest.main()
