# -*- coding: utf-8 -*-
"""#369: a connector whose sign-in was refused is a connector problem, not the model's sign-in. The failure card names the
connector, sends the user to the connectors page (not 各模型使用量), and offers to switch that connector off and answer again.
A reply that left a connector out says so under the reply, with a way to that connector."""
import importlib.util, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_connector_failure', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


M = load()
OLD = '連接器「Supabase」的授權被拒絕。請到連接器頁重新登入或更新金鑰，或先關閉這個連接器。'  # what Zook 0.12 and earlier stopped a reply with


def info(error, kind=None):
    return M.failure_info(dict(status='failed', error=error, **({'errorKind': kind} if kind else {})))


class ConnectorFailureTest(unittest.TestCase):
    def test_a_refused_connector_is_not_the_model_sign_in(self):
        for text in (OLD, '連接器「Supabase」這次無法使用：授權被拒絕，請重新登入或更新金鑰', '連接器「Supabase」這次無法使用：需要登入'):
            f = info(text)
            self.assertEqual(f['kind'], 'connector', text)
            self.assertFalse(f['retry'])
            self.assertNotIn('各模型使用量', f['next']); self.assertIn('Supabase', f['next']); self.assertIn('連接器頁', f['next'])
            self.assertEqual([a['action'] for a in f['actions']], ['connector', 'connector-off', 'redo-model'])
            self.assertEqual([a['label'] for a in f['actions']][:2], ['去連接器', '關閉這個連接器再重試'])
            self.assertTrue(all(a.get('name') == 'Supabase' for a in f['actions'][:2]))

    def test_even_when_the_cli_said_auth(self):
        self.assertEqual(info(OLD, 'auth')['kind'], 'connector')

    def test_only_the_whole_sentence_zook_writes_counts(self):
        for text in ('有一個連接器的授權被拒絕。', '連接器的授權被拒絕', '連接器「Supabase」的授權被拒絕', '前面還有字：' + OLD, OLD + '後面還有字',
                     '連接器「Supabase」這次無法使用：連不上這個網址。', '模型「X」的授權被拒絕。請到連接器頁重新登入或更新金鑰，或先關閉這個連接器。'):
            self.assertNotEqual(info(text)['kind'], 'connector', text)

    def test_other_failures_that_name_a_connector_keep_their_kind(self):
        self.assertEqual(info('Claude 的額度已用完，連接器「Supabase」也沒用到。')['kind'], 'quota')
        self.assertEqual(info('執行逾時：已超過時間上限（連接器還在等）。')['kind'], 'timeout')
        self.assertEqual(info('連接器「Supabase」設定錯誤，這次回覆未完成。')['kind'], 'other')  # only a refused or missing sign-in is the connector's
        self.assertEqual(info('模型「X」的授權被拒絕，請重新登入。')['kind'], 'auth')

    def test_the_model_sign_in_is_unchanged(self):
        f = info(M.ERROR_MESSAGES['auth'] % 'Claude', 'auth')
        self.assertEqual((f['kind'], f['actions'][0]['action']), ('auth', 'usage'))

    def test_a_left_out_connector_is_named_with_its_id(self):
        class Session: pass
        s = Session()
        s.unavailable = ['Supabase', 'Bot 工作區']; s.unavailable_why = {'Supabase': '授權被拒絕，請重新登入或更新金鑰'}
        s.lazy = {'Supabase': 'mcp-zook:abc'}
        s.inventory = {'mcp': [{'id': 'builtin:files', 'name': 'Bot 工作區'}, {'id': 'mcp-zook:abc', 'name': 'Supabase'}]}
        self.assertEqual(M.skipped_details(s), [dict(name='Supabase', id='mcp-zook:abc', why='授權被拒絕，請重新登入或更新金鑰'),
                                                dict(name='Bot 工作區', id='builtin:files', why='連不上')])


if __name__ == '__main__':
    unittest.main()
