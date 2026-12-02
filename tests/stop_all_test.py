# -*- coding: utf-8 -*-
"""全部停止: POST /api/stop-all stops every running reply and group discussion, ends their CLI processes and drops queued messages."""
import copy, http.client, importlib.util, json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_server_for_stop_all', SERVER); m = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(m)


class StopAllTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = m.Store(Path(self.temp.name) / 'data')
        self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token'); self.addCleanup(self.app.server_close)
        self.procs = []; self.addCleanup(self.reap)
        with self.store.lock:
            self.store.data['bots'] = [dict(id='b1', name='文案', messages=[], chats=[]), dict(id='b2', name='業務', messages=[], chats=[])]
            self.store.data['groups'] = []; self.store.data['jobs'] = []

    def reap(self):
        for p in self.procs:
            if p.poll() is None: p.kill()
            p.wait()

    def reply(self, bot_id, job_id, group=None):
        """A running reply with a long-running stand-in CLI (its own process group, like a real one)."""
        proc = subprocess.Popen(['/bin/sleep', '60'], start_new_session=True); self.procs.append(proc)
        owner = group or self.store.find('bots', bot_id)
        msg_id = 'm-' + job_id
        owner['messages'].append(dict(id=msg_id, role='assistant', content='', status='running', createdAt=m.NOW()))
        job = dict(id=job_id, botId=bot_id, messageId=msg_id, status='running')
        if group: job['groupId'] = group['id']
        self.store.data['jobs'].append(job); self.app.processes[job_id] = proc
        return job, proc

    def group(self, gid='g1', name='專案群'):
        g = dict(id=gid, name=name, botIds=['b1', 'b2'], messages=[], status='running', runId='r', activeJobId=None, activeJobIds=[])
        self.store.data['groups'].append(g); return g

    def stop(self):
        with self.store.lock: return m.stop_all(self.app, self.store)

    def dead(self, proc):
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: return False
        return True

    def test_nothing_running(self):
        r = self.stop()
        self.assertEqual((r['ok'], r['stopped'], r['items'], r['text']), (True, dict(replies=0, groups=0, queued=0), [], '目前沒有進行中的工作。'))

    def test_one_reply(self):
        with self.store.lock: job, proc = self.reply('b1', 'j1')
        r = self.stop()
        self.assertEqual(r['stopped'], dict(replies=1, groups=0, queued=0)); self.assertEqual(r['items'], [dict(type='bot', id='j1', name='文案', group='')])
        self.assertEqual(r['text'], '已停止 1 則回覆。')
        self.assertEqual(job['status'], 'cancelled'); self.assertTrue(self.dead(proc))
        self.assertEqual(self.store.data['bots'][0]['messages'][0]['status'], 'cancelled')

    def test_two_replies_in_different_bots(self):
        with self.store.lock: (j1, p1), (j2, p2) = self.reply('b1', 'j1'), self.reply('b2', 'j2')
        r = self.stop()
        self.assertEqual(r['stopped']['replies'], 2); self.assertEqual({x['name'] for x in r['items']}, {'文案', '業務'})
        self.assertEqual(r['text'], '已停止 2 則回覆。')
        self.assertTrue(self.dead(p1) and self.dead(p2)); self.assertEqual((j1['status'], j2['status']), ('cancelled', 'cancelled'))

    def test_a_running_group_discussion(self):
        with self.store.lock:
            g = self.group(); job, proc = self.reply('b1', 'j1', g); g['activeJobIds'] = ['j1']; g['activeJobId'] = 'j1'
        r = self.stop()
        self.assertEqual(r['stopped'], dict(replies=0, groups=1, queued=0)); self.assertEqual(r['items'], [dict(type='group', id='g1', name='專案群')])
        self.assertEqual(r['text'], '已停止 1 個群組討論。')
        self.assertEqual((g['status'], g['activeJobIds'], job['status']), ('idle', [], 'cancelled')); self.assertTrue(self.dead(proc))

    def test_mix_of_replies_and_group(self):
        with self.store.lock:
            g = self.group(); gjob, gproc = self.reply('b1', 'jg', g); g['activeJobIds'] = ['jg']
            job, proc = self.reply('b2', 'j2')
        r = self.stop()
        self.assertEqual(r['stopped'], dict(replies=1, groups=1, queued=0))  # the group's own reply is part of the group
        self.assertEqual(r['text'], '已停止 1 則回覆與 1 個群組討論。')
        self.assertTrue(self.dead(gproc) and self.dead(proc))
        self.assertEqual([j['status'] for j in self.store.data['jobs']], ['cancelled', 'cancelled'])

    def test_a_reply_of_an_idle_group_is_stopped_too(self):
        with self.store.lock: g = self.group(); g['status'] = 'idle'; job, proc = self.reply('b1', 'jg', g)
        r = self.stop()
        self.assertEqual(r['stopped'], dict(replies=1, groups=0, queued=0)); self.assertTrue(self.dead(proc)); self.assertEqual(job['status'], 'cancelled')

    def test_a_reattached_reply_is_ended_through_bg_stop(self):
        with self.store.lock:
            job, proc = self.reply('b1', 'j1'); self.app.processes.pop('j1'); job['reattach'] = True
        with mock.patch.object(m, 'bg_stop', return_value=True) as stopped: r = self.stop()
        self.assertEqual(r['stopped']['replies'], 1); stopped.assert_called_once_with(self.app, job)

    def test_queued_messages_are_dropped(self):
        with self.store.lock:
            job, proc = self.reply('b1', 'j1')
            self.store.data['bots'][0]['queue'] = [dict(id='q1', content='a'), dict(id='q2', content='b')]
            self.store.data['bots'][1]['queue'] = [dict(id='q3', content='c')]
        r = self.stop()
        self.assertEqual(r['stopped'], dict(replies=1, groups=0, queued=3)); self.assertEqual(r['text'], '已停止 1 則回覆，並清掉 3 則排隊的訊息。')
        self.assertEqual([b.get('queue') for b in self.store.data['bots']], [[], []])
        with mock.patch.object(self.app, 'queue_drain') as drain: self.app.queue_drain_all()
        drain.assert_not_called()  # nothing starts right after the stop

    def test_only_a_queue(self):
        with self.store.lock: self.store.data['bots'][0]['queue'] = [dict(id='q1', content='a')]
        r = self.stop()
        self.assertEqual((r['stopped'], r['text']), (dict(replies=0, groups=0, queued=1), '已清掉 1 則排隊的訊息。'))

    def test_second_call_is_idempotent(self):
        with self.store.lock: self.reply('b1', 'j1'); g = self.group(); g['activeJobIds'] = []
        first = self.stop(); second = self.stop()
        self.assertEqual(first['stopped'], dict(replies=1, groups=1, queued=0))
        self.assertEqual((second['ok'], second['stopped'], second['items'], second['text']), (True, dict(replies=0, groups=0, queued=0), [], '目前沒有進行中的工作。'))

    def test_task_run_of_the_group_stops(self):
        with self.store.lock:
            g = self.group(); g['taskRun'] = dict(status='running', tasks=[dict(id='t', status='running')])
        self.stop()
        self.assertEqual(g['taskRun']['status'], 'stopped'); self.assertEqual(g['taskRun']['tasks'][0]['status'], 'cancelled')

    def test_route(self):
        with self.store.lock: job, proc = self.reply('b1', 'j1')
        threading.Thread(target=self.app.serve_forever, daemon=True).start(); self.addCleanup(self.app.shutdown)
        port = self.app.server_address[1]

        def post(headers):
            c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
            c.request('POST', '/api/stop-all', body='{}', headers=dict({'Content-Type': 'application/json'}, **headers))
            r = c.getresponse(); out = r.status, json.loads(r.read() or b'{}'); c.close(); return out
        self.assertEqual(post({})[0], 403)  # no sign-in
        self.assertEqual(post({'Authorization': 'Bearer local-token', 'Origin': 'http://evil.example'})[0], 403)
        self.assertEqual(job['status'], 'running')
        status, body = post({'Authorization': 'Bearer local-token'})
        self.assertEqual(status, 200); self.assertEqual((body['ok'], body['stopped']['replies'], body['text']), (True, 1, '已停止 1 則回覆。'))
        self.assertEqual(job['status'], 'cancelled'); self.assertTrue(self.dead(proc))
        self.assertEqual(post({'Authorization': 'Bearer local-token'})[1]['stopped'], dict(replies=0, groups=0, queued=0))

    def test_a_paired_phone_is_allowed_only_this_route(self):
        self.assertTrue(m.device_may('POST', '/api/stop-all'))
        for method, path in (('GET', '/api/stop-all'), ('DELETE', '/api/stop-all'), ('PATCH', '/api/stop-all'), ('POST', '/api/stop-all/x'), ('POST', '/api/stop-allx'),
                             ('POST', '/api/bots'), ('POST', '/api/choose-folder'), ('POST', '/api/schedules')):
            self.assertFalse(m.device_may(method, path), (method, path))

    # ---- A message Zook had already accepted when 全部停止 was pressed must not start afterwards (#397).
    def serve(self):
        threading.Thread(target=self.app.serve_forever, daemon=True).start(); self.addCleanup(self.app.shutdown)

    def post(self, path, body):
        c = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=15)
        c.request('POST', path, body=json.dumps(body), headers={'Content-Type': 'application/json', 'Authorization': 'Bearer local-token'})
        r = c.getresponse(); out = r.status, json.loads(r.read() or b'{}'); c.close(); return out

    def slow_inventory(self):
        """inventory_for waits here until released: the moment between accepting a message and starting its reply."""
        inside, release = threading.Event(), threading.Event(); self.addCleanup(release.set)

        def wait(*a, **k): inside.set(); release.wait(10); return {}
        patch = mock.patch.object(m, 'inventory_for', wait); patch.start(); self.addCleanup(patch.stop)
        return inside, release

    def until(self, check):
        end = time.monotonic() + 5
        while time.monotonic() < end and not check(): time.sleep(.02)
        self.assertTrue(check())

    def test_an_accepted_message_does_not_start_after_the_stop(self):
        self.serve(); inside, release = self.slow_inventory()
        with mock.patch.object(self.app, 'send_to_bot', return_value={'id': 'new'}) as send:
            self.assertEqual(self.post('/api/chat', {'botId': 'b1', 'content': '你好', 'clientId': 'client-0001'}), (202, {'accepted': True}))
            self.assertTrue(inside.is_set()); self.stop(); release.set()
            self.until(lambda: self.store.data['bots'][0]['messages'])
            send.assert_not_called()
        last = self.store.data['bots'][0]['messages'][-1]
        self.assertEqual(last['status'], 'failed'); self.assertIn('這則訊息沒有送出', last['note']); self.assertIn('全部停止', last['note'])

    def test_an_accepted_message_does_not_get_in_line_after_the_stop(self):
        with self.store.lock: self.store.data['bots'][0]['preparing'] = True
        self.serve(); inside, release = self.slow_inventory()
        self.post('/api/chat', {'botId': 'b1', 'content': '你好', 'clientId': 'client-0002'}); self.stop(); release.set()
        self.until(lambda: self.store.data['bots'][0]['messages'])
        self.assertFalse(self.store.data['bots'][0].get('queue'))

    def test_a_message_sent_after_the_stop_starts(self):
        self.serve(); self.stop()
        with mock.patch.object(m, 'inventory_for', return_value={}), mock.patch.object(self.app, 'send_to_bot', return_value={'id': 'new'}) as send:
            self.assertEqual(self.post('/api/chat', {'botId': 'b1', 'content': '你好', 'clientId': 'client-0003'}), (202, {'jobId': 'new'}))
        send.assert_called_once()

    def held_request(self, path, body):
        """The request arrives while the lock is held; 全部停止 goes first, and then it gets the lock."""
        self.serve(); out = []; seen = threading.Event(); real = m.stop_count
        with mock.patch.object(m, 'stop_count', side_effect=lambda app: (real(app), seen.set())[0]):
            with self.store.lock:
                t = threading.Thread(target=lambda: out.append(self.post(path, body))); t.start()
                self.assertTrue(seen.wait(5)); m.stop_all(self.app, self.store)
            t.join(10)
        return out[0]

    def test_a_group_message_waiting_for_the_lock_does_not_start(self):
        with self.store.lock: self.group()['status'] = 'idle'
        with mock.patch.object(self.app, 'user_group_message', return_value={'runId': 'r'}) as send:
            status, body = self.held_request('/api/groups/g1/messages', {'content': '大家好'})
        send.assert_not_called(); self.assertEqual(status, 409); self.assertIn('全部停止', body['error'])

    def test_group_continue_waiting_for_the_lock_does_not_start(self):
        with self.store.lock: self.group()['status'] = 'idle'
        with mock.patch.object(self.app, 'continue_group', return_value='r') as go: status, _ = self.held_request('/api/groups/g1/continue', {})
        go.assert_not_called(); self.assertEqual(status, 409)

    def test_redo_in_flight_does_not_start(self):
        with self.store.lock: self.store.data['bots'][0]['messages'] = [dict(id='u', role='user', content='問題', createdAt=m.NOW())]
        self.serve(); inside, release = self.slow_inventory(); out = []
        with mock.patch.object(self.app, 'send_to_bot', return_value={'id': 'new'}) as send:
            t = threading.Thread(target=lambda: out.append(self.post('/api/chat/redo', {'botId': 'b1', 'mode': 'again'}))); t.start()
            self.assertTrue(inside.wait(5)); self.stop(); release.set(); t.join(10)
        send.assert_not_called(); self.assertEqual(out[0][0], 409); self.assertEqual(len(self.store.data['bots'][0]['messages']), 1)

    def test_the_phone_sees_a_reply_left_in_a_group_that_ended(self):
        with self.store.lock:
            g = self.group(); g['status'] = 'idle'; self.reply('b1', 'j1', g)
            home = m.mobile_home(self.store); self.assertTrue(home['groups'][0]['running'])
            self.store.data['groups'] = []; home = m.mobile_home(self.store)
        self.assertEqual([b['running'] for b in home['bots']], [True, False])  # its group is gone

    def test_a_script_message_waiting_for_the_lock_does_not_start(self):
        with self.store.lock: self.store.data['bots'][0]['scripts'] = True
        api = m.ScriptApi(self.app); self.addCleanup(api.close); out = []; seen = threading.Event(); real = m.stop_count

        def post():
            c = http.client.HTTPConnection('127.0.0.1', api.server.server_address[1], timeout=15)
            c.request('POST', '/v1/agents/b1/messages', body=json.dumps({'content': '你好'}), headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + api.token})
            out.append(c.getresponse().status); c.close()
        with mock.patch.object(m, 'inventory_for', return_value={}), mock.patch.object(self.app, 'send_to_bot', return_value={'id': 'new'}) as send, \
                mock.patch.object(m, 'stop_count', side_effect=lambda app: (real(app), seen.set())[0]):
            with self.store.lock:
                t = threading.Thread(target=post); t.start(); self.assertTrue(seen.wait(5)); m.stop_all(self.app, self.store)
            t.join(10)
        send.assert_not_called(); self.assertEqual(out, [409])

    def test_discarding_a_paused_discussion_is_not_refused(self):
        with self.store.lock: g = self.group(); g['status'] = 'idle'; g['paused'] = {'x': 1}
        status, _ = self.held_request('/api/groups/g1/continue', {'discard': True})  # it starts nothing
        self.assertEqual(status, 200); self.assertNotIn('paused', g)

    def test_an_approved_tool_of_a_stopped_reply_does_not_start_a_group(self):
        with self.store.lock:
            self.store.data['bots'][0]['isAdmin'] = True; g = self.group(); g['status'] = 'idle'; self.reply('b1', 'j1')
        tools = {t[0]['name']: t[1] for t in self.app.app_tools(self.store.data['bots'][0], m.runtime_module(), job_id='j1')}
        self.stop()
        with mock.patch.object(self.app, 'post_group_message') as post:
            with self.assertRaises(RuntimeError): tools['zook_start_group_discussion']({'group_name': '專案群', 'message': '開始'})
        post.assert_not_called()

    def test_an_approved_tool_of_a_stopped_reply_does_not_make_a_bot(self):
        with self.store.lock: self.store.data['bots'][0]['isAdmin'] = True; self.reply('b1', 'j1')
        tools = {t[0]['name']: t[1] for t in self.app.app_tools(self.store.data['bots'][0], m.runtime_module(), job_id='j1')}
        self.stop()
        with mock.patch.object(self.app, 'want_intro') as intro:
            with self.assertRaises(RuntimeError): tools['zook_create_bot']({'name': '新人'})
        intro.assert_not_called(); self.assertNotIn('新人', [b['name'] for b in self.store.data['bots']])

    def test_no_tool_of_a_stopped_reply_changes_anything(self):
        with self.store.lock:
            self.store.data['bots'][0]['isAdmin'] = True; self.reply('b1', 'j1')
            self.store.data['memories'] = [dict(id='m1', botId='', content='喜歡藍色', createdAt=m.NOW())]
            self.store.data['schedules'] = [dict(id='s1', botId='b1', content='早報', time='09:00', repeat='daily', on=True)]
        names = [b['name'] for b in self.store.data['bots']]
        tools = {t[0]['name']: t[1] for t in self.app.app_tools(self.store.data['bots'][0], m.runtime_module(), job_id='j1')}
        self.stop(); before = {k: copy.deepcopy(self.store.data.get(k)) for k in ('bots', 'groups', 'memories', 'schedules')}
        calls = dict(zook_update_bot={'bots': [{'bot_name': names[1], 'jobTitle': '新職稱'}]}, zook_create_group={'bot_names': names[:2], 'name': '新群組'},
                     zook_remember={'content': '新的記憶'}, zook_forget={'content': '喜歡藍色'}, zook_create_schedule={'content': '晚報', 'repeat': 'daily', 'time': '18:00'},
                     zook_update_schedule={'schedule_id': 's1', 'enabled': 'off'}, zook_delete_schedule={'schedule_id': 's1'})
        for name, args in calls.items():
            with self.subTest(name), self.assertRaisesRegex(RuntimeError, '已經停止'): tools[name](args)
        self.assertEqual({k: self.store.data.get(k) for k in before}, before)

    def test_a_stopped_reply_does_not_commit_to_git(self):
        with self.store.lock: self.reply('b1', 'j1')
        repo = Path(self.temp.name) / 'repo'; subprocess.run(['git', 'init', '-q', str(repo)], check=True)
        with mock.patch.object(m, 'GIT_KINDS', ('codex',)), mock.patch.object(m, 'git_repo', return_value=True), mock.patch.object(m, 'bot_access', return_value=('folder', str(repo))), mock.patch.object(m, 'git_commit', return_value={}) as commit:
            tools = m.git_tools(self.store, self.store.data['bots'][0], 'folder', str(repo), m.runtime_module(), 'codex', 'j1')
            self.stop()
            with self.assertRaisesRegex(RuntimeError, '已經停止'): tools[0][1]({'message': 'x'})
        commit.assert_not_called()

    def test_a_stopped_reply_does_not_start_a_summary(self):
        with self.store.lock:
            job, _ = self.reply('b1', 'j1'); m.ensure_chats(self.store.data['bots'][0]); bot = self.store.data['bots'][0]; job['chatId'] = bot['chats'][0]['id']
            talk = [dict(id='x%d' % i, role='user', content='話') for i in range(8)] + [dict(id='m-j1', role='assistant', content='')]
        self.stop()
        with mock.patch.object(m, 'chat_messages', return_value=talk), mock.patch.object(self.app, '_run_attempt') as run:
            self.assertEqual(self.app.compact_chat('j1', '原本的', ('codex', ''), bot, {}), '原本的')
        run.assert_not_called()

    def test_a_stopped_reply_can_call_no_tool_from_the_moment_of_the_stop(self):
        with self.store.lock: self.reply('b1', 'j1')
        session = mock.Mock(closed=False); self.app.workers['j1'] = dict(session=session); go = threading.Event(); self.addCleanup(go.set); session.close.side_effect = lambda: go.wait(5)
        self.stop(); self.assertIs(session.closed, True)  # not only once the closing thread gets to it

    def test_a_stop_while_a_backup_is_checked_stays_stopped(self):
        with self.store.lock:
            job, _ = self.reply('b1', 'j1'); job['autoChain'] = [['claude', '', ''], ['codex', '', ''], ['grok', '', '']]; self.store.data['bots'][0]['autoAssigned'] = True
        asked = []
        def recheck(*a, **k): asked.append(a[2]); len(asked) == 1 and self.stop()
        with mock.patch.object(m, 'find_cli', return_value='/bin/true'), mock.patch.object(m, 'auto_billing_stale', return_value=False), mock.patch.object(m, 'auto_recheck_live', side_effect=recheck), \
                mock.patch.object(m, 'run_problem', return_value='要檢查'), mock.patch.object(self.app, '_run_attempt') as run:
            self.app._run_job('j1', '你好', 'claude', '', None, {})
        run.assert_not_called(); self.assertEqual(len(asked), 1); self.assertEqual(job['status'], 'cancelled')

    def test_no_further_sign_in_is_checked_after_the_stop(self):
        with self.store.lock: self.reply('b1', 'j1')
        asked = []
        def check(key, ask): asked.append(key); self.stop(); return dict(signedIn=True)
        with mock.patch.object(m, 'sign_in_checked', side_effect=check): m.auto_recheck(self.store, ['codex', 'grok'], 'j1')
        self.assertEqual(asked, ['codex'])

    def test_a_stop_just_before_a_backup_is_checked_asks_no_sign_in(self):
        with self.store.lock: job, _ = self.reply('b1', 'j1'); job['autoChain'] = [['claude', '', '']]; self.store.data['bots'][0]['autoAssigned'] = True
        real = m.pin_attempt
        def pin(*a): out = real(*a); self.stop(); return out
        with mock.patch.object(m, 'find_cli', return_value='/bin/true'), mock.patch.object(m, 'auto_billing_stale', return_value=False), mock.patch.object(m, 'pin_attempt', side_effect=pin), \
                mock.patch.object(m, 'sign_in_checked', return_value=dict(signedIn=True)) as ask, mock.patch.object(self.app, '_run_attempt') as run:
            self.app._run_job('j1', '你好', 'claude', '', None, {})
        ask.assert_not_called(); run.assert_not_called(); self.assertEqual(job['status'], 'cancelled')

    def test_a_team_asked_for_before_the_stop_is_not_drafted(self):
        self.serve(); inside, release = self.slow_inventory(); out = []
        with mock.patch.object(self.app, '_run_attempt') as run:
            t = threading.Thread(target=lambda: out.append(self.post('/api/team/draft', {'goal': '新品上市'}))); t.start()
            self.assertTrue(inside.wait(5)); self.stop(); release.set(); t.join(10)
        run.assert_not_called(); self.assertEqual(out[0][0], 409); self.assertIn('全部停止', out[0][1]['error']); self.assertEqual(self.store.data['jobs'], [])

    def test_a_team_made_before_the_stop_does_not_start(self):
        self.serve(); inside, release, out = threading.Event(), threading.Event(), []; self.addCleanup(release.set)
        def wait(*a, **k): inside.set(); release.wait(10); return False
        with mock.patch.object(m, 'match_stale', side_effect=wait), mock.patch.object(self.app, 'create_team', return_value={}) as make:
            t = threading.Thread(target=lambda: out.append(self.post('/api/team', {'kickoff': True}))); t.start()
            self.assertTrue(inside.wait(5)); self.stop(); release.set(); t.join(10)
        make.assert_not_called(); self.assertEqual(out[0][0], 409)

    def test_a_summary_made_for_a_reply_is_stopped_but_not_counted(self):
        with self.store.lock: self.reply('b1', 'j1'); helper, proc = self.reply('b1', 'j2'); helper['internal'] = 'summary'
        r = self.stop()
        self.assertEqual((r['stopped']['replies'], r['text'], len(r['items'])), (1, '已停止 1 則回覆。', 1)); self.assertEqual(helper['status'], 'cancelled'); self.assertTrue(self.dead(proc))

    def test_a_stopped_group_summary_is_not_a_failed_one(self):
        with self.store.lock:
            g = self.group(); g['messages'] = [dict(id='x%d' % i, role='user', content='話') for i in range(m.GROUP_COMPACT_AT + 5)]
        with mock.patch.object(m, 'billing_still_ok', return_value=True), mock.patch.object(self.app, '_run_attempt', side_effect=lambda *a, **k: self.stop()) as run:
            self.app.compact_group('g1', 'r')
        run.assert_called_once(); self.assertEqual((g.get('compactFails', 0), g.get('compactOff'), g.get('compacting')), (0, None, None))

    def test_a_schedule_run_by_hand_before_the_stop_does_not_start(self):
        with self.store.lock: self.store.data['schedules'] = [dict(id='s1', botId='b1', content='早報', time='09:00', repeat='daily', on=True)]
        self.serve(); inside, release = self.slow_inventory(); out = []
        with mock.patch.object(self.app, 'run_schedule', return_value='') as run:
            t = threading.Thread(target=lambda: out.append(self.post('/api/schedules/s1/run', {}))); t.start()
            self.assertTrue(inside.wait(5)); self.stop(); release.set(); t.join(10)
        run.assert_not_called(); self.assertEqual(out[0][0], 409)

    def test_the_stop_is_remembered_when_zook_closes_before_it_looks_at_what_was_cut_off(self):
        with self.store.lock:
            old = dict(id='old', botId='b1', chatId='c', messageId='m', status='failed', interrupted=m.NOW()); self.store.data['jobs'] = [old]
            g = self.group(); g['status'] = 'idle'; g['taskRun'] = dict(status='stopped', interrupted=m.NOW(), tasks=[])
        message = dict(id='m', status='failed')
        with mock.patch.object(self.app, 'resume_place', return_value=([], {}, message, 0)): self.stop()
        saved = json.loads((Path(self.temp.name) / 'data/swarmr.json').read_text())
        self.assertTrue(saved['jobs'][0]['resumeSeen']); self.assertTrue(saved['groups'][0]['taskRun']['resumeSeen']); self.assertTrue(message['resumable'])

    def test_what_was_cut_off_is_not_carried_on_after_the_stop(self):
        """全部停止 while Zook is still getting ready to carry on what its last close cut short."""
        with self.store.lock:
            old = dict(id='old', botId='b1', chatId='c', messageId='m', status='failed', interrupted=m.NOW()); self.store.data['jobs'] = [old]
            g = self.group(); g['status'] = 'idle'; g['taskRun'] = dict(status='stopped', interrupted=m.NOW(), tasks=[])
        message = dict(id='m', status='failed')
        with mock.patch.object(m, 'inventory_for', side_effect=lambda *a, **k: (self.stop(), {})[1]), mock.patch.object(self.app, 'continue_job') as go, \
                mock.patch.object(self.app, 'task_pickup') as pick, mock.patch.object(self.app, 'resume_place', return_value=([], {}, message, 0)):
            self.app.resume_interrupted()
        go.assert_not_called(); pick.assert_not_called()
        self.assertTrue(old['resumeSeen']); self.assertTrue(g['taskRun']['resumeSeen'])  # nor at the next start
        self.assertTrue(message['resumable'])  # the user can still press 接著做


if __name__ == '__main__': unittest.main()
