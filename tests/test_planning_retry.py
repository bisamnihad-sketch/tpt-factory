"""The planner retries unusable output on the same pinned lane, and nothing else.

A provider that spends the answer budget on reasoning tokens returns empty content or
non-JSON output. That is a truncated answer, not a dead lane: the next attempt asks
the same model for less reasoning. A refused call (quota/402/auth) is never retried
and never handed to a different model - tests/test_planning_model.py owns that contract;
these tests pin the retry half.
"""
import json
import unittest
from unittest.mock import patch

import _support


class PlanningRetry(unittest.TestCase):
    def setUp(self):
        from oakwonder import planning
        self.P = planning

    def post_with(self, *results):
        return patch.object(self.P, '_api_key', return_value='test-key'), \
               patch.object(self.P, '_post_chat', side_effect=list(results))

    def test_truncated_answer_is_retried_at_lower_reasoning(self):
        empty = {'choices': [{'message': {'content': ''}, 'finish_reason': 'length'}]}
        good = {'choices': [{'message': {'content': '{"blueprints": []}'}, 'finish_reason': 'stop'}]}
        p_key, p_post = self.post_with(empty, good)
        with p_key, p_post as post:
            self.assertEqual(json.loads(self.P.ask('plan')), {"blueprints": []})
        self.assertEqual(post.call_count, 2)
        first = post.call_args_list[0].args[0]
        second = post.call_args_list[1].args[0]
        self.assertEqual(first['reasoning_effort'], 'medium')
        self.assertEqual(second['reasoning_effort'], 'low')
        # same model on both attempts: the pin does not move
        for body in (first, second):
            self.assertEqual(body['model'], 'glm-5.3-flash')

    def test_all_three_attempts_failing_names_the_reason(self):
        empty = {'choices': [{'message': {'content': ''}, 'finish_reason': 'length'}]}
        p_key, p_post = self.post_with(empty, empty, empty)
        with p_key, p_post as post:
            with self.assertRaisesRegex(RuntimeError, 'no usable JSON'):
                self.P.ask('plan')
        self.assertEqual(post.call_count, 3)
        last = post.call_args_list[-1].args[0]
        self.assertEqual(last['reasoning_effort'], 'none')

    def test_refused_call_is_not_retried(self):
        refused = self.P._RefusedCall('HTTP 402 spending-limit')
        p_key, p_post = self.post_with(refused)
        with p_key, p_post as post:
            with self.assertRaisesRegex(RuntimeError, '402'):
                self.P.ask('plan')
        self.assertEqual(post.call_count, 1)


if __name__ == '__main__':
    unittest.main()
