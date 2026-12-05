"""Planning must use the requested model/effort without changing independent QA."""
import io
import json
import unittest
from unittest.mock import patch
import _support
from oakwonder import blueprints as BP


class _FakeResponse:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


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

    def test_exact_model_effort_and_no_tools_direct_http(self):
        P = self.planner()
        self.assertFalse(hasattr(P, 'subprocess'), 'planning must not spawn a nested CLI subprocess')
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured['url'] = req.full_url
            captured['headers'] = {k.lower(): v for k, v in req.header_items()}
            captured['body'] = json.loads(req.data.decode('utf-8'))
            captured['timeout'] = timeout
            return _FakeResponse({'choices': [{'message': {'content': '{"ok": true}'}, 'finish_reason': 'stop'}]})

        with patch.object(P, '_api_key', return_value='test-key-123'), \
             patch.object(P.urllib.request, 'urlopen', side_effect=fake_urlopen):
            self.assertEqual(json.loads(P.ask('Reply with JSON')), {'ok': True})

        self.assertEqual(P.PROVIDER, 'opencode-go')
        self.assertEqual(captured['url'], P.URL)
        self.assertEqual(captured['headers']['authorization'], 'Bearer test-key-123')
        self.assertTrue(captured['headers'].get('x-opencode-session'))
        body = captured['body']
        self.assertEqual(body['model'], 'glm-5.3-flash')
        self.assertEqual(body['reasoning_effort'], 'medium')
        self.assertNotIn('tools', body)
        self.assertNotIn('tool_choice', body)

    def test_provider_failure_is_not_hidden_by_another_model(self):
        P = self.planner()
        err = P.urllib.error.HTTPError(P.URL, 429, 'Too Many Requests', {}, io.BytesIO(b'quota exhausted'))
        with patch.object(P, '_api_key', return_value='test-key-123'), \
             patch.object(P.urllib.request, 'urlopen', side_effect=err) as mock_open:
            with self.assertRaisesRegex(RuntimeError, 'quota exhausted'):
                P.ask('plan')
        self.assertEqual(mock_open.call_count, 1)


if __name__ == '__main__':
    unittest.main()
