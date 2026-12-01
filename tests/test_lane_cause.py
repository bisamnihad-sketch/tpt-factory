"""A build that dies in two seconds must say why.

Three real builds reported "process exited without a result file" while the log's own last
lines said "Out of credits ... xAI". The classifier reads that tail once and names the lane.
"""
import os
import tempfile
import unittest

import _support


class LaneCause(unittest.TestCase):
    def setUp(self):
        import server
        self.S = server

    def log(self, text):
        fd, path = tempfile.mkstemp(suffix='.log')
        with os.fdopen(fd, 'w') as f:
            f.write(text)
        self.addCleanup(os.unlink, path)
        return path

    def test_out_of_credits_is_named(self):
        path = self.log('\u2500\u2500 \u26a1 Out of credits \u2500\u2500\nAdd credits with xAI\n')
        got = self.S.lane_cause('process exited without a result file', path)
        self.assertIn('out of credits', got)
        self.assertIn('Settings', got)
        self.assertIn(os.path.basename(path), got)

    def test_billing_disabled_is_named(self):
        path = self.log('403 PERMISSION_DENIED / BILLING_DISABLED on aiplatform.googleapis.com')
        got = self.S.lane_cause('build failed', path)
        self.assertIn('billing disabled', got)

    def test_gateway_memory_loss_is_named(self):
        # f226929b, 2026-12-01: two builds at once, host memory critical, the
        # gateway lost the worker and the log closed on the disconnect line.
        path = self.log(
            'Managed worker lost: managed_worker_failed\n'
            'ws send failed error_type=WebSocketDisconnect\n'
            'kanban dispatch: system memory pressure is critical\n'
            '\u2664 Hermes\n'
            'Gateway disconnected; turn outcome is unknown. Resume the printed session ID\n'
        )
        got = self.S.lane_cause('process exited without a result file', path)
        self.assertIn('ran out of memory', got)
        self.assertIn('one at a time', got)

    def test_specific_reason_is_left_alone(self):
        path = self.log('Out of credits')
        self.assertEqual(self.S.lane_cause(
            'Blocked at 05b pagecheck: text fits its box', path), '')

    def test_quiet_log_yields_nothing(self):
        path = self.log('everything worked, no idea why the wrapper exited')
        self.assertEqual(self.S.lane_cause('process exited without a result file', path), '')

    def test_missing_log_file_is_not_an_error(self):
        self.assertEqual(self.S.lane_cause('', '/nonexistent/nope.log'), '')


if __name__ == '__main__':
    unittest.main()
