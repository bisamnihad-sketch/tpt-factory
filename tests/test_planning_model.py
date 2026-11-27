"""Planning must use the requested model/effort without changing independent QA."""
import json
import subprocess
import unittest
from unittest.mock import patch
import _support
from oakwonder import blueprints as BP


class PlanningModel(unittest.TestCase):
    def planner(self):
        import importlib.util
        self.assertIsNotNone(importlib.util.find_spec('oakwonder.planning'), 'dedicated planner is missing')
        from oakwonder import planning
        return planning

    def test_blueprint_default_uses_dedicated_planning_lane(self):
        self.planner()
        with patch('oakwonder.planning.ask', return_value='{"blueprints": []}') as ask:
            self.assertEqual(BP._ask('grade-specific plan'), {"blueprints": []})
            ask.assert_called_once_with('grade-specific plan')

    def test_exact_model_effort_and_no_tools(self):
        P = self.planner()
        with patch.object(P.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, 'Session: test\n{"ok":true}\nsession_id: test\n', '')) as run:
            self.assertEqual(json.loads(P.ask('Reply with JSON')), {"ok": True})
        args = run.call_args.args[0]
        self.assertEqual(args[args.index('-m') + 1], 'glm-5.3-flash')
        self.assertEqual(args[args.index('--reasoning') + 1], 'medium')
        self.assertEqual(args[args.index('--provider') + 1], 'opencode-go')
        self.assertEqual(args[args.index('-t') + 1], '')
        self.assertIn('--ignore-rules', args)
        self.assertIn('--ignore-user-config', args)

    def test_provider_failure_is_not_hidden_by_another_model(self):
        P = self.planner()
        with patch.object(P.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, '', 'quota exhausted')) as run:
            with self.assertRaisesRegex(RuntimeError, 'quota exhausted'):
                P.ask('plan')
        self.assertEqual(run.call_count, 1)


if __name__ == '__main__':
    unittest.main()
