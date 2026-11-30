"""The planner retries unusable output on the same pinned lane, and nothing else.

A provider that spends the answer budget on reasoning returns rc=0 with no JSON. That is a
truncated answer, not a dead lane: the next attempt asks the same model for less reasoning.
A refused call (quota/402/auth) is never retried and never handed to a different model -
tests/test_planning_model.py owns that contract; these tests pin the retry half.
"""
import json
import subprocess
import unittest
from unittest.mock import patch

import _support


class PlanningRetry(unittest.TestCase):
    def setUp(self):
        from oakwonder import planning
        self.P = planning

    def run_with(self, *results):
        return patch.object(self.P.subprocess, 'run', side_effect=list(results))

    def test_truncated_answer_is_retried_at_lower_reasoning(self):
        empty = subprocess.CompletedProcess([], 0, 'Session: x\n', '')
        good = subprocess.CompletedProcess([], 0, '{"blueprints": []}\n', '')
        with self.run_with(empty, good) as run:
            self.assertEqual(json.loads(self.P.ask('plan')), {"blueprints": []})
        self.assertEqual(run.call_count, 2)
        first = run.call_args_list[0].args[0]
        second = run.call_args_list[1].args[0]
        self.assertEqual(first[first.index('--reasoning') + 1], 'medium')
        self.assertEqual(second[second.index('--reasoning') + 1], 'low')
        # same model and provider on both attempts: the pin does not move
        for args in (first, second):
            self.assertEqual(args[args.index('-m') + 1], 'glm-5.3-flash')
            self.assertEqual(args[args.index('--provider') + 1], 'opencode-go')

    def test_all_three_attempts_failing_names_the_reason(self):
        empty = subprocess.CompletedProcess([], 0, 'Session: x\n', '')
        with self.run_with(empty, empty, empty) as run:
            with self.assertRaisesRegex(RuntimeError, 'no usable JSON'):
                self.P.ask('plan')
        self.assertEqual(run.call_count, 3)
        last = run.call_args_list[-1].args[0]
        self.assertEqual(last[last.index('--reasoning') + 1], 'none')

    def test_refused_call_is_not_retried(self):
        with self.run_with(subprocess.CompletedProcess([], 1, '', 'HTTP 402 spending-limit')) as run:
            with self.assertRaisesRegex(RuntimeError, '402'):
                self.P.ask('plan')
        self.assertEqual(run.call_count, 1)


if __name__ == '__main__':
    unittest.main()
