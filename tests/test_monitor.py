import json
import re
import unittest
import urllib.error
from unittest.mock import patch

import providers
import server


class AntigravityFallbackTests(unittest.TestCase):
    def test_summary_unavailable_uses_model_quota(self):
        def fake(url, headers, body=None, timeout=15):
            if url.endswith('loadCodeAssist'):
                return {}
            if url.endswith('retrieveUserQuotaSummary'):
                raise urllib.error.HTTPError(url, 404, 'Not Found', None, None)
            return {'models': {'gemini-test': {'quotaInfo': {
                'remainingFraction': 0.65, 'resetTime': '2030-01-01T00:00:00Z'}}}}
        with patch.object(providers, '_http_json', fake):
            result = providers._fetch_antigravity_once('test-token', None)
        self.assertEqual(result['gemini_5h']['remaining_percent'], 65)
        self.assertEqual(result['gemini_5h']['source'], 'models_fallback')
        self.assertIsNone(result['gemini_5h']['duration_minutes'])
        self.assertTrue(result['warnings'])

    def test_auth_error_is_not_silenced(self):
        def fake(url, headers, body=None, timeout=15):
            if url.endswith('loadCodeAssist'): return {}
            raise urllib.error.HTTPError(url, 401, 'Unauthorized', None, None)
        with patch.object(providers, '_http_json', fake):
            with self.assertRaises(urllib.error.HTTPError):
                providers._fetch_antigravity_once('test-token', None)


class LocalSecurityTests(unittest.TestCase):
    def setUp(self):
        self.client = server.create_app(server.MonitorState()).test_client()
        self.base = 'http://127.0.0.1:18429'

    def test_cross_origin_and_rebinding_rejected(self):
        with patch.object(server.autostart, 'set_autostart') as change:
            res = self.client.post('/api/autostart', base_url=self.base,
                                   data='x', content_type='text/plain',
                                   headers={'Origin': 'https://example.com'})
            self.assertEqual(res.status_code, 403)
            change.assert_not_called()
        self.assertEqual(self.client.get('/api/status', base_url='http://evil.example:18429').status_code, 403)

    def test_mutation_requires_token(self):
        with patch.object(server.autostart, 'set_autostart', return_value=True) as change:
            self.assertEqual(self.client.post('/api/autostart', base_url=self.base).status_code, 403)
            page = self.client.get('/', base_url=self.base).get_data(as_text=True)
            token = json.loads(re.search(r'const monitorToken = (.*?);', page).group(1))
            response = self.client.post('/api/autostart', base_url=self.base,
                                        json={'enabled': True}, headers={'X-Monitor-Token': token})
            self.assertEqual(response.status_code, 200)
            change.assert_called_once_with(True)

if __name__ == '__main__': unittest.main()
