import json
import re
import unittest
import urllib.error
from unittest.mock import patch

import providers
import server


class AntigravityFallbackTests(unittest.TestCase):
    def test_missing_credential_and_cli_gives_install_instructions(self):
        with patch.object(providers, '_read_antigravity_credential', side_effect=RuntimeError('no credential')), \
             patch.object(providers, 'find_agy_executable', return_value=None):
            result = providers.fetch_antigravity()
        self.assertFalse(result['ok'])
        self.assertIn('未检测到 agy CLI', result['error'])
        self.assertIn('https://antigravity.google/cli/install.ps1', result['error'])

    def test_expired_credential_and_missing_cli_gives_install_instructions(self):
        with patch.object(providers, '_read_antigravity_credential', return_value={'access_token': 'dummy', 'expiry': '2020-01-01T00:00:00Z'}), \
             patch.object(providers, 'find_agy_executable', return_value=None), \
             patch.object(providers, '_fetch_antigravity_once') as fetch:
            result = providers.fetch_antigravity()
        self.assertIn('未检测到 agy CLI', result['error'])
        fetch.assert_not_called()

    def test_401_and_403_without_cli_give_install_instructions(self):
        for status in (401, 403):
            with self.subTest(status=status), \
                 patch.object(providers, '_read_antigravity_credential', return_value={'access_token': 'dummy'}), \
                 patch.object(providers, 'find_agy_executable', return_value=None), \
                 patch.object(providers, '_refresh_antigravity_via_agy', return_value=False), \
                 patch.object(providers, '_fetch_antigravity_once', side_effect=urllib.error.HTTPError('https://example.test', status, 'Error', None, None)):
                result = providers.fetch_antigravity()
            self.assertIn('未检测到 agy CLI', result['error'])
            self.assertIn(f'HTTP {status}', result['error'])

    def test_401_with_cli_suggests_login_instead_of_installation(self):
        with patch.object(providers, '_read_antigravity_credential', return_value={'access_token': 'dummy'}), \
             patch.object(providers, 'find_agy_executable', return_value='agy.exe'), \
             patch.object(providers, '_refresh_antigravity_via_agy', return_value=False), \
             patch.object(providers, '_fetch_antigravity_once', side_effect=urllib.error.HTTPError('https://example.test', 401, 'Error', None, None)):
            result = providers.fetch_antigravity()
        self.assertIn('运行 agy 并登录', result['error'])
        self.assertNotIn('未检测到 agy CLI', result['error'])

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

    def test_status_exposes_application_version(self):
        from version import VERSION
        response = self.client.get('/api/status', base_url=self.base)
        self.assertEqual(response.json['version'], VERSION)

    def test_theme_setting_is_saved_and_returned(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch.object(providers, 'SETTINGS_PATH', Path(tmp) / 'settings.json'):
            page = self.client.get('/', base_url=self.base).get_data(as_text=True)
            token = json.loads(re.search(r'const monitorToken = (.*?);', page).group(1))
            response = self.client.post('/api/settings', base_url=self.base, json={'theme': 'forest'},
                                        headers={'X-Monitor-Token': token})
            self.assertEqual(response.json['settings']['theme'], 'forest')
            self.assertEqual(providers.load_settings()['theme'], 'forest')

    def test_mini_panel_settings_are_shared_with_status(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch.object(providers, 'SETTINGS_PATH', Path(tmp) / 'settings.json'):
            state = server.MonitorState()
            state.update_settings({'theme': 'navy', 'show_used_percent': True})
            settings = state.get_snapshot()['settings']
            self.assertEqual(settings['theme'], 'navy')
            self.assertTrue(settings['show_used_percent'])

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

class CreditsAndRecommendationsTests(unittest.TestCase):
    def _workspace(self, name, remaining, reset_hours, **kwargs):
        return {'account_id': name, 'name': name, 'bound': True, 'structure': kwargs.get('structure', 'team'),
                'usage': {'ok': True, 'allowed': True, 'session_5h': {'remaining_percent': remaining, 'reset_at': 1000 + reset_hours * 3600},
                          'weekly': {'remaining_percent': remaining, 'reset_at': 1000 + reset_hours * 3600}}}

    def test_recommendation_uses_reset_and_remaining(self):
        slow = self._workspace('slow', 90, 20)
        soon = self._workspace('soon', 50, 2)
        self.assertEqual(providers.recommend_codex_workspace([slow, soon], now=1000)['account_id'], 'soon')
        soon['usage']['limit_reached'] = True
        self.assertEqual(providers.recommend_codex_workspace([slow, soon], now=1000)['account_id'], 'slow')
        slow['usage']['weekly'] = None
        self.assertIsNone(providers.recommend_codex_workspace([slow, soon], now=1000))

    def test_hidden_personal_and_expired_data_excluded(self):
        personal = self._workspace('personal', 99, 1, structure='personal')
        self.assertIsNone(providers.recommend_codex_workspace([personal], now=1000))
        self.assertIsNotNone(providers.recommend_codex_workspace([personal], show_personal=True, now=1000))
        self.assertIsNone(providers.recommend_codex_workspace([personal], show_personal=True, now=5000))

    def test_free_accounts_are_not_recommended(self):
        free = self._workspace('free', 99, 1)
        paid = self._workspace('paid', 60, 5)
        free['plan_type'] = 'free'
        paid['plan_type'] = 'team'
        self.assertEqual(providers.recommend_codex_workspace([free, paid], now=1000)['account_id'], 'paid')
        self.assertIsNone(providers.recommend_codex_workspace([free], now=1000))
        free['usage']['plan_type'] = 'FREE'
        free['plan_type'] = 'team'
        self.assertIsNone(providers.recommend_codex_workspace([free], now=1000))

    def test_credit_details_are_filtered_and_sorted(self):
        def fake(url, headers, body=None, timeout=15):
            if url.endswith('/usage'):
                return {'rate_limit_reset_credits': {'available_count': 3}}
            return {'credits': [
                {'status':'available','title':'later','expires_at':'2030-01-02T00:00:00Z'},
                {'status':'redeemed','expires_at':'2028-01-01T00:00:00Z'},
                {'status':'available','title':'earlier','expires_at':'2030-01-01T00:00:00Z'},
                {'status':'available','title':'no expiry','expires_at':None}]}
        with patch.object(providers, '_http_json', fake):
            result = providers._fetch_single_codex_usage({'access_token':'test','account_id':'test'})
        self.assertEqual([x['title'] for x in result['reset_credit_details']], ['earlier','later','no expiry'])
        self.assertTrue(result['reset_credit_details'][2]['expiry_known'])
        self.assertIsNone(result['reset_credit_details'][2]['expires_at'])

    def test_credit_detail_failure_preserves_usage(self):
        def fake(url, headers, body=None, timeout=15):
            if url.endswith('/usage'): return {'rate_limit_reset_credits': {'available_count': 1}}
            raise urllib.error.HTTPError(url, 429, 'Too Many Requests', None, None)
        with patch.object(providers, '_http_json', fake):
            result = providers._fetch_single_codex_usage({'access_token':'test','account_id':'test'})
        self.assertTrue(result['ok'])
        self.assertIsNone(result['reset_credit_details'])
        self.assertTrue(result['reset_credit_details_error'])


class MiniPanelTests(unittest.TestCase):
    def test_dpi_scaled_dimensions_and_position(self):
        import mini_popup
        self.assertEqual(mini_popup._scaled_px(60, 96), 60)
        self.assertEqual(mini_popup._scaled_px(60, 144), 90)
        self.assertEqual(mini_popup._scaled_px(60, 192), 120)
        self.assertEqual(mini_popup._scaled_px(0, 192), 0)
        x, y = mini_popup._panel_position(3200, 2100, 1200, 700, (1920, 0, 5760, 2160), 192)
        self.assertGreaterEqual(x, 1920)
        self.assertLessEqual(x + 1200, 5760)
        self.assertLessEqual(y + 700, 2100 - 48)

    def test_antigravity_missing_reset_timer_and_missing_bucket(self):
        import mini_popup
        snapshot = {'antigravity': {'ok': True, 'third_party_5h': {'remaining_percent': 100, 'used_percent': 0, 'reset_at': None}}, 'codex': {}}
        row = mini_popup._build_rows(snapshot)[1]
        self.assertEqual(row['s5_reset'], '计时未开始')
        self.assertEqual(row['wk_reset'], '--')

    def test_position_avoids_icon_on_secondary_monitor(self):
        import mini_popup
        x, y = mini_popup._panel_position(-100, 740, 600, 300, (-1920, 0, 0, 720))
        self.assertGreaterEqual(x, -1920)
        self.assertLessEqual(x + 600, 0)
        self.assertLessEqual(y + 300, 716)
        x, y = mini_popup._panel_position(500, 20, 600, 300, (0, 0, 1920, 1040))
        self.assertGreaterEqual(y, 44)

    def test_click_toggles_mini_panel(self):
        import queue
        from unittest.mock import Mock
        import mini_popup
        panel = mini_popup.MiniHoverPanel.__new__(mini_popup.MiniHoverPanel)
        panel._queue = queue.Queue()
        panel._visible = False
        panel._pending_show_job = None
        panel.root = Mock()
        def show(x, y): panel._visible = True
        def hide(): panel._visible = False
        panel._show_at = Mock(side_effect=show)
        panel._hide_now = Mock(side_effect=hide)
        panel.notify_toggle(100, 200)
        panel._poll_queue()
        panel._show_at.assert_called_once_with(100, 200)
        panel.notify_toggle(100, 200)
        panel._poll_queue()
        panel._hide_now.assert_called_once()

    def test_outside_mouse_click_hides_but_inside_click_does_not(self):
        import queue
        from unittest.mock import Mock
        import mini_popup
        panel = mini_popup.MiniHoverPanel.__new__(mini_popup.MiniHoverPanel)
        panel._queue = queue.Queue()
        panel._visible = True
        panel._anchor_pos = (50, 300)
        panel.root = Mock()
        panel.root.winfo_rootx.return_value = 100
        panel.root.winfo_rooty.return_value = 100
        panel.root.winfo_width.return_value = 200
        panel.root.winfo_height.return_value = 100
        panel._hide_now = Mock()
        panel.notify_mouse_down(150, 150)
        panel.notify_mouse_down(50, 300)
        panel._poll_queue()
        panel._hide_now.assert_not_called()
        panel.notify_mouse_down(400, 400)
        panel._poll_queue()
        panel._hide_now.assert_called_once()

    def test_remaining_bar_uses_red_to_green_and_preserves_unknown(self):
        import mini_popup
        self.assertIsNone(mini_popup._remaining_bar(None))
        self.assertIsNone(mini_popup._remaining_bar({'remaining_percent': None}))
        self.assertEqual(mini_popup._remaining_bar({'remaining_percent': 0}), (0, '#df5658'))
        self.assertEqual(mini_popup._remaining_bar({'remaining_percent': 50}), (50, '#e0a849'))
        self.assertEqual(mini_popup._remaining_bar({'remaining_percent': 100}), (100, '#3aae65'))
        self.assertEqual(mini_popup._remaining_bar({'remaining_percent': 120})[0], 100)

    def test_used_and_remaining_bars_have_opposite_lengths(self):
        import mini_popup
        bucket = {'remaining_percent': 80}
        remaining = mini_popup._display_bar(bucket, False)
        used = mini_popup._display_bar(bucket, True)
        self.assertEqual(remaining[0], 80)
        self.assertEqual(used[0], 20)
        self.assertEqual(remaining[1], used[1])
        self.assertIsNone(mini_popup._display_bar(None, True))

    def test_all_themes_have_complete_mini_panel_palettes(self):
        import mini_popup
        self.assertEqual(len(mini_popup.THEMES), 16)
        self.assertEqual(len(mini_popup.THEME_PAIRS), 8)
        self.assertEqual({name for pair in mini_popup.THEME_PAIRS for name in pair}, set(mini_popup.THEMES))
        self.assertEqual(set(mini_popup.THEMES), set(mini_popup.THEME_NAMES))
        baseline = set(mini_popup.THEMES['dark'])
        for palette in mini_popup.THEMES.values():
            self.assertEqual(set(palette), baseline)

    def test_web_and_mini_theme_order_match(self):
        import mini_popup
        from pathlib import Path
        html = (Path(__file__).resolve().parents[1] / 'templates' / 'index.html').read_text(encoding='utf-8')
        definition = re.search(r'const themePairs = \[(.*?)\n    \];', html, re.S).group(1)
        ids = re.findall(r'id:"([a-z_]+)"', definition)
        self.assertEqual(ids, [name for pair in mini_popup.THEME_PAIRS for name in pair])
        swatches = dict(re.findall(r'id:"([a-z_]+)", color:"(#[0-9a-f]{6})"', definition))
        self.assertEqual(swatches, mini_popup.THEME_SWATCHES)
        self.assertEqual(len(set(swatches.values())), 16)

    def test_current_and_recommended_labels_can_coexist(self):
        import mini_popup
        snapshot = {'codex': {'recommendation': {'account_id': 'a'}, 'workspaces': [
            {'account_id': 'a', 'name': 'Primary', 'bound': True, 'is_primary': True,
             'usage': {'ok': True}},
            {'account_id': 'b', 'name': 'Other', 'bound': True, 'is_primary': False,
             'usage': {'ok': True}},
        ]}}
        rows = mini_popup._build_rows(snapshot)[-2:]
        self.assertTrue(rows[0]['is_current'] and rows[0]['is_recommended'])
        self.assertIn('[当前][推荐]', rows[0]['name'])
        self.assertFalse(rows[1]['is_current'] or rows[1]['is_recommended'])

    def test_nearest_known_expiry_and_partial_data(self):
        import mini_popup
        now = 2000000000
        snapshot = {'codex': {'recommendation': {'account_id':'x'}, 'workspaces': [
            {'account_id':'x', 'name':'Space', 'bound':True, 'usage': {'ok':True, 'reset_credits':2,
                'reset_credit_details':[{'expires_at':now + 4000,'expiry_known':True}],
                'session_5h':None,'weekly':None}}]}}
        with patch.object(mini_popup.time, 'time', return_value=now):
            rows = mini_popup._build_rows(snapshot)
        row = rows[-1]
        self.assertIn('推荐', row['name'])
        self.assertTrue(row['credit_expiry'].endswith('*'))

if __name__ == '__main__': unittest.main()
