# -*- coding: utf-8 -*-
"""主持人分工 with an order: 「成員（等 甲）：要做的事」 starts that member after 甲 has handed in, with 甲's words and files to read. With no
「等」, or one that cannot be followed, everyone starts at the same time as before."""
import http.client, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from task_engine_test import load

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
CLI = r'''#!/usr/bin/env python3
import json, os, re, sys, time
a = sys.argv[1:]; kind = os.path.basename(sys.argv[0]); log = os.environ['GROUP_LOG']
if a[:2] == ['login', 'status']: print('Logged in using ChatGPT'); sys.exit(0)
if a[:2] == ['auth', 'status']: print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai'})); sys.exit(0)
if 'app-server' in a or '--help' in a or '--version' in a: sys.exit(0)
began = time.time(); s = sys.stdin.read()
name = re.search(r'現在輪到你（(.+?)）回覆', s); name = name.group(1) if name else 'solo'
role = next((r for r, mark in (('split_follow', '使用者這次只點名你'), ('split_check', '輪到你查核'), ('split_redo', '驗收後退回你的部分'), ('split_resave', 'Zook 檢查到'), ('split_plan', '你負責分工'), ('split_work', '只完成分派給你'), ('split_merge', '你負責彙整')) if mark in s), 'free')
flag = lambda x: os.path.exists(log + '.' + x)
if name == 'solo': time.sleep(3)
talk = s[s.find('群組對話紀錄：'):]
text = name + '的成果'
folder = re.search(r'要給群組的產出請存到 (.+?)（只放', s); shared = re.search(r'群組共用檔案在 [^：]+：(.+?)。', s)
if role == 'split_work' and flag('fail.' + name): time.sleep(0.2); sys.exit(3)
if role == 'split_work' and name == '文案' and flag('save'): open(os.path.join(folder.group(1), '文案.txt'), 'w').write('copy'); text += '，已存到群組檔案：文案.txt'
if role == 'split_work' and name == '文案' and flag('claim'): text += '，已存到群組檔案：文案.txt'
if role in ('split_plan', 'split_follow'): text = open(log + '.plan').read()
if role == 'split_redo' and flag('redofail.' + name): sys.exit(3)
if role == 'split_redo': text = name + '的新版'
if role == 'split_check': text = '【判定】同意'
if role == 'split_merge': text = '【結論】好\n【待你決定】無\n【行動項目】無\n【未解問題】無'
if role == 'split_merge' and flag('back'): text = open(log + '.back').read(); os.unlink(log + '.back')
time.sleep(0.4)
open(log, 'a').write(json.dumps(dict(name=name, role=role, began=began, ended=time.time(), sees=[n for n in ('文案', '設計', '影片') if n + '：' + n + '的成果' in talk], files=shared.group(1) if shared else '',
                                     after=(re.search(r'你排在 (.+?) 之後', s) or [None, ''])[1], together='其他成員正同時做' in s, new=[n for n in ('文案', '設計', '影片') if n + '：' + n + '的新版' in talk], todo=(re.search(r'視為待辦清單[^）]*）：(.+)', s) or [None, ''])[1], own='文案 自己做的部分沒有另外查核' in s, readonly='查核員：等其他成員交件後只讀查核' in ''.join(l for l in s.split('\n') if l.startswith('- ' + name + '（')), missing=re.findall(r'（Zook：(.+?)。收尾時要寫明', s)), ensure_ascii=False) + '\n')
if kind == 'claude': print(json.dumps({'type': 'result', 'result': text, 'is_error': False}))
else: print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': text}})); print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 100, 'output_tokens': 50}}))
'''
CAP = {'test_a_pause_between_batches_keeps_the_order': '2', 'test_a_member_that_left_while_paused_did_not_hand_in': '1'}


class SplitOrderRun(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.log = self.root / 'runs.log'
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name in ('codex', 'claude'): cli = self.root / 'bin' / name; cli.write_text(CLI); cli.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', GROUP_LOG=str(self.log), ZOOK_SECRETS_DIR=str(self.root / 'secrets'))
        self.env.pop('ZOOK_GROUP_REPLY_CAP', None); self.env.pop('ZOOK_GROUP_BUSY_WAIT', None)
        if self._testMethodName in CAP: self.env['ZOOK_GROUP_REPLY_CAP'] = CAP[self._testMethodName]
        if self._testMethodName == 'test_waiting_too_long_for_a_busy_member': self.env['ZOOK_GROUP_BUSY_WAIT'] = '1'
        self.start(); self.req('PATCH', '/api/settings', {'permissionMode': 'auto'})
        self.bots = {n: self.req('POST', '/api/bots', {'name': n, 'provider': p})[1]['id'] for n, p in (('主持', 'codex'), ('文案', 'claude'), ('設計', 'codex'), ('影片', 'claude'), ('查核員', 'codex'))}

    def start(self):
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=self.env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def stop(self): self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close()
    def tearDown(self): self.stop(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close()
        return resp.status, json.loads(data)

    def flag(self, name, text='x'): Path(str(self.log) + '.' + name).write_text(text, encoding='utf-8')

    def group(self, names=('主持', '文案', '設計', '影片'), **more):
        status, group = self.req('POST', '/api/groups', dict({'botIds': [self.bots[n] for n in names], 'hostId': self.bots['主持'], 'mode': 'split', 'checkMode': 'none'}, **more)); self.assertEqual(status, 201, group)
        return group

    def settle(self, group):
        for _ in range(300):
            found = self.req('GET', '/api/groups/' + group['id'])[1]['group']
            if found['status'] != 'running': return found
            time.sleep(.1)
        self.fail('discussion did not finish')

    def say(self, group, plan, text='做一支短片'):
        self.flag('plan', plan)
        status, body = self.req('POST', '/api/groups/%s/messages' % group['id'], {'content': text}); self.assertEqual(status, 202, body)
        return self.settle(group)

    def runs(self): return [json.loads(x) for x in self.log.read_text().splitlines()] if self.log.exists() else []
    def run_of(self, name): return next(r for r in self.runs() if r['name'] == name and r['role'] == 'split_work')
    def workers(self): return [r['name'] for r in self.runs() if r['role'] == 'split_work']
    def said(self, group): return [m['content'] for m in group['messages'] if m['role'] == 'system']

    def test_the_later_member_starts_after_the_earlier_and_reads_its_work(self):
        self.flag('save')
        found = self.say(self.group(), '本次目標與產出：短片\n文案：寫文案\n設計（等 文案）：照文案做圖\n影片（等 文案、設計）：剪片')
        copy, design, film = (self.run_of(n) for n in ('文案', '設計', '影片'))
        self.assertGreaterEqual(design['began'], copy['ended']); self.assertGreaterEqual(film['began'], design['ended'])
        self.assertEqual((copy['sees'], design['sees'], film['sees']), ([], ['文案'], ['文案', '設計']))
        self.assertIn('文案.txt', design['files']); self.assertEqual((copy['after'], design['after'], film['after']), ('', '文案', '文案、設計')); self.assertEqual((copy['together'], design['together'], film['together']), (True, False, False))
        self.assertEqual([r['role'] for r in self.runs()], ['split_plan'] + ['split_work'] * 3 + ['split_merge'])  # no turn more than before
        self.assertTrue(any('設計 等 文案' in x for x in self.said(found)), self.said(found))

    def test_without_an_order_everyone_starts_at_once(self):
        found = self.say(self.group(), '本次目標與產出：短片\n文案：寫文案，寫完等設計看過\n設計：做圖\n影片：剪片')
        runs = [self.run_of(n) for n in ('文案', '設計', '影片')]
        self.assertLess(max(r['began'] for r in runs), min(r['ended'] for r in runs)); self.assertEqual([r['sees'] for r in runs], [[]] * 3)
        self.assertFalse(any('先後' in x for x in self.said(found)))

    def test_members_of_one_batch_do_not_see_each_other(self):
        self.say(self.group(), '文案：寫文案\n設計（等 文案）：做圖\n影片（等 文案）：剪片')
        self.assertEqual((self.run_of('設計')['sees'], self.run_of('影片')['sees']), (['文案'], ['文案']))
        self.assertLess(self.run_of('影片')['began'], self.run_of('設計')['ended']); self.assertLess(self.run_of('設計')['began'], self.run_of('影片')['ended'])

    def test_an_order_that_cannot_be_followed_starts_everyone(self):
        for plan in ('文案（等 設計）：寫\n設計（等 文案）：做圖\n影片：剪片', '文案：寫\n設計（等 小明）：做圖\n影片：剪片'):
            if self.log.exists(): self.log.unlink()
            found = self.say(self.group(), plan); runs = [self.run_of(n) for n in ('文案', '設計', '影片')]
            self.assertLess(max(r['began'] for r in runs), min(r['ended'] for r in runs)); self.assertEqual([r['after'] for r in runs], [''] * 3)
            self.assertTrue(any('先後' in x and '同時開始' in x for x in self.said(found)), self.said(found))

    def test_the_check_waits_for_every_batch(self):
        self.say(self.group(names=('主持', '文案', '設計', '查核員'), checkMode='pick', checkerId=self.bots['查核員']), '文案：寫\n設計（等 文案）：做圖\n查核員（等 設計）：看')
        self.assertEqual([(r['name'], r['role']) for r in self.runs()], [('主持', 'split_plan'), ('文案', 'split_work'), ('設計', 'split_work'), ('查核員', 'split_check'), ('主持', 'split_merge')])

    def test_waiting_for_the_member_zook_picked_to_check(self):
        g = self.group(names=('主持', '文案', '設計'), checkMode='auto'); self.flag('save')  # 自動 picks 文案, the only one of another vendor
        found = self.say(g, '本次目標與產出：一句介紹\n\n文案：寫一句介紹。這次不做查核。\n設計（等 文案）：照文案做圖。\n主持（主持人）：確認分工與先後順序，不另外寫。\n\n**我負責的部分**\n\n順序是文案先寫，設計等文案交出後再做。')
        self.assertEqual([(r['name'], r['role']) for r in self.runs()], [('主持', 'split_plan'), ('文案', 'split_work'), ('設計', 'split_work'), ('文案', 'split_check'), ('主持', 'split_merge')])
        copy, design = self.run_of('文案'), self.run_of('設計'); self.assertGreaterEqual(design['began'], copy['ended'])
        self.assertEqual((design['sees'], copy['readonly']), (['文案'], False)); self.assertIn('文案.txt', design['files'])
        self.assertIn('照主持人排的先後：設計 等 文案；前面的人交出成果後才開始。', self.said(found))

    def test_a_checker_that_made_work_fixes_it_when_sent_back(self):
        g = self.group(names=('主持', '文案', '設計'), checkMode='auto'); self.flag('back', '【退回】文案：補上年份')
        self.say(g, '文案：寫\n設計（等 文案）：做圖')
        self.assertEqual([(r['name'], r['role']) for r in self.runs()][-3:], [('主持', 'split_merge'), ('文案', 'split_redo'), ('主持', 'split_merge')])

    def test_a_checker_the_user_picked_is_not_made_to_work(self):
        for names in (('主持', '查核員', '設計'), ('主持', '查核員', '設計', '影片')):
            if self.log.exists(): self.log.unlink()
            found = self.say(self.group(names=names, checkMode='pick', checkerId=self.bots['查核員']), '查核員：寫\n設計（等 查核員）：做圖\n影片：剪片')
            self.assertNotIn('查核員', self.workers()); self.assertEqual(self.runs()[-2]['role'], 'split_check')
            self.assertTrue(any('主持人寫的「設計 等 查核員」略過' in x for x in self.said(found)), self.said(found))
            self.assertTrue(any(x.startswith('查核員 是這個群組的查核員') and '設計' in x and '不等它' in x for x in self.said(found)), self.said(found))

    def test_only_the_part_that_waits_for_the_picked_checker_is_left_out(self):
        found = self.say(self.group(names=('主持', '查核員', '設計', '影片'), checkMode='pick', checkerId=self.bots['查核員']), '設計（等 查核員）：做圖\n影片（等 設計）：剪片')
        self.assertEqual(self.workers(), ['設計', '影片']); self.assertEqual(self.run_of('影片')['after'], '設計')
        said = [x for x in self.said(found) if '略過' in x]; self.assertEqual(len(said), 1); self.assertIn('「設計 等 查核員」略過', said[0]); self.assertIn('影片 等 設計', said[0])

    def redone(self): return [r for r in self.runs() if r['role'] == 'split_redo']

    def test_work_sent_back_is_redone_in_the_same_order(self):
        for more in (dict(checkMode='auto'), dict(checkMode='none')):
            if self.log.exists(): self.log.unlink()
            self.flag('back', '【退回】設計：重做\n【退回】文案：補上年份')
            self.say(self.group(names=('主持', '文案', '設計'), **more), '文案：寫\n設計（等 文案）：做圖')
            first, then = self.redone(); self.assertEqual((first['name'], then['name']), ('文案', '設計'))
            self.assertGreaterEqual(then['began'], first['ended']); self.assertEqual((then['new'], then['after']), (['文案'], '文案'))
            self.assertEqual([r['role'] for r in self.runs()].count('split_redo'), 2)

    def test_the_order_reaches_past_a_member_that_is_not_redone(self):
        self.flag('back', '【退回】影片：重做\n【退回】文案：補上年份')
        self.say(self.group(), '文案：寫\n設計（等 文案）：做圖\n影片（等 設計）：剪片')
        self.assertEqual([r['name'] for r in self.redone()], ['文案', '影片']); self.assertEqual(self.redone()[1]['new'], ['文案'])

    def test_only_the_later_one_sent_back_does_not_wait(self):
        self.flag('back', '【退回】設計：重做'); found = self.say(self.group(names=('主持', '文案', '設計')), '文案：寫\n設計（等 文案）：做圖')
        self.assertEqual([(r['name'], r['after']) for r in self.redone()], [('設計', '')]); self.assertFalse(any('沒有開始' in x for x in self.said(found)))

    def test_a_redo_that_failed_holds_the_one_after_it(self):
        self.flag('back', '【退回】文案：改\n【退回】設計：改'); self.flag('redofail.文案')
        found = self.say(self.group(names=('主持', '文案', '設計')), '文案：寫\n設計（等 文案）：做圖')
        self.assertEqual(self.redone(), []); self.assertTrue(any('文案 沒有交出成果，設計' in x for x in self.said(found)), self.said(found))
        self.assertIn('設計 最後一次回覆沒有完成：文案 沒有交出成果，要等它的成果才能做，所以沒有開始', self.runs()[-1]['missing'])

    def test_what_was_handed_in_is_checked_when_another_could_not_start(self):
        self.flag('fail.設計')
        found = self.say(self.group(names=('主持', '文案', '設計', '影片', '查核員'), checkMode='pick', checkerId=self.bots['查核員']), '文案：寫\n設計：做圖\n影片（等 設計）：剪片')
        check = [r for r in self.runs() if r['role'] == 'split_check']; self.assertEqual(len(check), 1); self.assertIn('只查核 文案', check[0]['todo'])
        self.assertTrue(any('設計、影片' in x and '只查核已交出的 文案' in x for x in self.said(found)), self.said(found))

    def test_without_an_order_half_the_work_is_still_not_checked(self):
        self.flag('fail.設計')
        self.say(self.group(names=('主持', '文案', '設計', '查核員'), checkMode='pick', checkerId=self.bots['查核員']), '文案：寫\n設計：做圖')
        self.assertNotIn('split_check', [r['role'] for r in self.runs()])

    def test_a_checker_that_failed_its_own_part_still_checks_the_others(self):
        self.flag('fail.文案'); self.say(self.group(names=('主持', '文案', '設計', '查核員'), checkMode='auto'), '文案：寫\n設計（等 文案）：做圖\n查核員：整理資料')
        self.assertEqual([(r['name'], r['role']) for r in self.runs()], [('主持', 'split_plan'), ('查核員', 'split_work'), ('文案', 'split_check'), ('主持', 'split_merge')])
        self.assertFalse(self.runs()[-1]['own'])  # nothing of its own came in

    def test_its_own_part_is_said_not_to_be_checked(self):
        for back in ('', '【退回】設計：改'):
            if self.log.exists(): self.log.unlink()
            if back: self.flag('back', back)
            found = self.say(self.group(names=('主持', '文案', '設計'), checkMode='auto'), '文案：寫\n設計（等 文案）：做圖')
            self.assertEqual(self.said(found).count('文案 自己做的部分沒有另外查核。'), 1); self.assertTrue(self.runs()[-1]['own'])

    def test_a_failed_member_holds_those_after_it(self):
        self.flag('fail.文案')
        found = self.say(self.group(), '文案：寫\n設計（等 文案）：做圖\n影片（等 設計）：剪片')
        self.assertEqual(self.workers(), [])  # nobody pretends to have what was not handed in
        said = self.said(found)
        self.assertTrue(any(x.startswith('文案 沒有交出成果，設計 ') for x in said), said); self.assertTrue(any(x.startswith('設計 沒有交出成果，影片 ') for x in said), said)
        told = next(r for r in self.runs() if r['role'] == 'split_merge')['missing']  # the host is told why, once for each
        self.assertEqual(told, ['文案 這次沒有交出成果：回覆失敗', '設計 這次沒有交出成果：文案 沒有交出成果，要等它的成果才能做，所以沒有開始',
                                '影片 這次沒有交出成果：設計 沒有交出成果，要等它的成果才能做，所以沒有開始'])

    def test_a_file_said_but_not_there_holds_those_after_it(self):
        self.flag('claim')
        found = self.say(self.group(), '文案：寫\n設計（等 文案）：做圖\n影片：剪片')
        self.assertEqual(sorted(self.workers()), ['影片', '文案']); self.assertTrue(any('文案.txt' in x and '設計' in x and '沒有開始' in x for x in self.said(found)), self.said(found))

    def test_a_busy_member_is_waited_for_before_the_next_batch(self):
        self.assertEqual(self.req('POST', '/api/chat', {'botId': self.bots['文案'], 'content': '你好'})[0], 202)
        self.say(self.group(), '文案：寫\n設計（等 文案）：做圖\n影片：剪片')
        self.assertEqual(self.workers(), ['影片', '文案', '設計']); self.assertIn('文案', self.run_of('設計')['sees'])

    def test_waiting_too_long_for_a_busy_member(self):
        self.assertEqual(self.req('POST', '/api/chat', {'botId': self.bots['文案'], 'content': '你好'})[0], 202)
        found = self.say(self.group(), '文案：寫\n設計（等 文案）：做圖\n影片：剪片')
        self.assertEqual(self.workers(), ['影片']); self.assertTrue(any('設計' in x and '沒有開始' in x for x in self.said(found)), self.said(found))

    def test_a_pause_between_batches_keeps_the_order(self):
        g = self.group(); found = self.say(g, '文案：寫\n設計（等 文案）：做圖\n影片（等 設計）：剪片')
        self.assertEqual(self.workers(), ['文案']); self.assertEqual(found['paused']['kind'], 'steps')
        self.stop(); self.start()  # Zook closed and opened meanwhile
        self.assertEqual(self.req('POST', '/api/groups/%s/continue' % g['id'], {})[0], 202); self.settle(g)
        self.assertEqual(self.workers(), ['文案', '設計', '影片']); self.assertEqual(self.run_of('設計')['sees'], ['文案'])

    def test_a_member_that_left_while_paused_did_not_hand_in(self):
        g = self.group(); self.say(g, '文案：寫\n設計（等 文案）：做圖\n影片：剪片')
        self.req('PATCH', '/api/groups/' + g['id'], {'botIds': [self.bots[n] for n in ('主持', '設計', '影片')]})
        for _ in range(4):
            if self.req('POST', '/api/groups/%s/continue' % g['id'], {})[0] != 202: break
            self.settle(g)
        self.assertEqual(self.workers(), ['影片'])

    def test_stopping_ends_every_batch(self):
        g = self.group(); self.flag('plan', '文案：寫\n設計（等 文案）：做圖\n影片（等 設計）：剪片')
        self.req('POST', '/api/groups/%s/messages' % g['id'], {'content': '做一支短片'})
        for _ in range(100):
            if any(r['role'] == 'split_plan' for r in self.runs()): break
            time.sleep(.05)
        self.assertLess(self.req('POST', '/api/groups/%s/stop' % g['id'], {})[0], 300); time.sleep(2)
        self.assertNotIn('設計', self.workers()); self.assertNotIn('影片', self.workers())

    def test_stopping_between_two_batches(self):
        g = self.group(); self.flag('plan', '文案：寫\n設計（等 文案）：做圖\n影片（等 設計）：剪片')
        self.assertEqual(self.req('POST', '/api/chat', {'botId': self.bots['設計'], 'content': '你好'})[0], 202)  # busy: the second batch waits for it
        self.req('POST', '/api/groups/%s/messages' % g['id'], {'content': '做一支短片'})
        for _ in range(100):
            if '文案' in self.workers(): break
            time.sleep(.05)
        self.assertEqual(self.workers(), ['文案']); self.assertLess(self.req('POST', '/api/groups/%s/stop' % g['id'], {})[0], 300)
        self.assertEqual(self.settle(g)['status'], 'idle'); time.sleep(4)  # 設計 is free again by now
        self.assertEqual(self.workers(), ['文案']); self.assertNotIn('split_merge', [r['role'] for r in self.runs()])

    def test_a_word_put_in_between_keeps_the_order(self):
        g = self.group(); self.flag('plan', '文案：寫\n設計（等 文案）：做圖\n影片（等 設計）：剪片')
        self.assertEqual(self.req('POST', '/api/chat', {'botId': self.bots['設計'], 'content': '你好'})[0], 202)
        self.req('POST', '/api/groups/%s/messages' % g['id'], {'content': '做一支短片'})
        for _ in range(100):
            if '文案' in self.workers(): break
            time.sleep(.05)
        status, body = self.req('POST', '/api/groups/%s/messages' % g['id'], {'content': '圖要用藍色'}); self.assertEqual((status, body['interjected']), (202, True))
        found = self.settle(g)
        self.assertEqual(self.workers()[:3], ['文案', '設計', '影片']); self.assertIn('文案', self.run_of('設計')['sees']); self.assertIn('設計', self.run_of('影片')['sees'])
        self.assertFalse(any('沒有開始' in x for x in self.said(found)), self.said(found))

    def test_work_handed_out_later_follows_its_order_too(self):
        self.say(self.group(), '【派工】設計（等 文案）：做圖\n【派工】文案：寫', text='@主持 把剩下的做完')
        self.assertEqual(self.workers(), ['文案', '設計']); self.assertEqual(self.run_of('設計')['after'], '文案')


class SplitOrderWords(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.m = load()

    def order(self, plan, names=('甲', '乙', '丙'), checkers=(), idle=()):
        bots = [dict(id=n, name=n) for n in ('主持',) + tuple(names) + tuple(checkers)]
        return self.m.split_order(plan, bots, [n for n in names if n not in idle], '主持', checkers)

    def test_how_the_note_may_be_written(self):
        for line in ('乙（等 甲）：做', '乙(等甲)：做', '- **乙**（等 @甲 完成後）：做', '2. 乙（Claude）（等待 甲 交件）: 做', '乙（Claude，等 甲）：做', '【派工】乙（等 甲）：做'):
            self.assertEqual(self.order('甲：寫\n' + line), ({'乙': ['甲']}, False), line)
        self.assertEqual(self.order('丙（等 甲、乙）：做'), ({'丙': ['甲', '乙']}, False)); self.assertEqual(self.order('丙（等 甲和乙）：做'), ({'丙': ['甲', '乙']}, False))

    def test_what_they_are_waited_for_may_be_said(self):
        for note in ('等甲交稿後', '等 甲 完成初稿後', '等甲寫完文案後再開始', '等 甲 的初稿', '等甲的成果', '等 甲 完成初稿', '等甲定稿'):
            self.assertEqual(self.order('甲：寫\n乙（%s）：做' % note), ({'乙': ['甲']}, False), note)
        for note in ('等甲方案完成後', '等甲組交稿後', '等小明交稿後', '等 甲 小明'): self.assertEqual(self.order('乙（%s）：做' % note), ({}, True), note)

    def test_an_order_in_a_heading_or_after_the_colon(self):
        for line in ('### 乙（等甲）', '**乙（等 甲）**', '乙：等甲寫完再做', '乙：等 甲 完成後做圖', '乙：（等 甲）做圖', '乙：做圖（等甲交稿後）', '乙：先收資料，等甲完成後做圖', '### 乙：等甲'):
            self.assertEqual(self.order('甲：寫\n' + line), ({'乙': ['甲']}, False), line)
        for line in ('乙：（等 小明）做圖', '乙：等小明交稿後做圖', '### 乙（等小明）', '乙：等甲組完成後做'): self.assertEqual(self.order(line), ({}, True), line)
        self.assertEqual(self.m.split_plain('乙：等 甲 完成後**做圖**', [dict(id=n, name=n) for n in '甲乙']), '乙：等 甲 完成後**做圖**')

    def test_usual_ways_to_write_the_plan(self):
        who = ('甲', '乙', '丙')
        for line in ('- **乙**（等甲、丙）：做', '* 乙（等 甲、丙 完成）：做', '1. **乙（等 甲、丙）**：做', '2) 乙 （ 等「甲」和「丙」） ：做', '**乙**（等 **甲**、**丙** 完成後）: 做', '• 乙（等甲，丙）：做'):
            self.assertEqual(self.order('甲：寫\n丙：寫\n' + line, names=who), ({'乙': ['甲', '丙']}, False), line)
        names = ('Ann Lee', 'Bob', 'Copy Writer 2')
        for line in ('- **Bob**（等 Ann Lee、Copy Writer 2）：x', 'Bob (等Ann Lee, Copy Writer 2完成): x', '3. Bob（等 @Ann Lee 和 @Copy Writer 2 交稿後）：x'):
            self.assertEqual(self.order(line, names=names), ({'Bob': ['Ann Lee', 'Copy Writer 2']}, False), line)

    def test_names_with_marks_or_inside_other_names(self):
        self.assertEqual(self.order('甲方（等 客服（日班））：做', names=('甲', '甲方', '客服（日班）')), ({'甲方': ['客服（日班）']}, False))
        self.assertEqual(self.order('Ann B（等 Ann）：x', names=('Ann', 'Ann B')), ({'Ann B': ['Ann']}, False))
        self.assertEqual(self.order('乙（等 和平）：做', names=('和平', '乙')), ({'乙': ['和平']}, False))

    def test_what_is_not_an_order(self):
        for plan in ('甲：寫，寫完等乙看過', '乙（等一下）：做', '乙（等比例）：做', '乙：等比例縮放', '乙：等一下再做', '乙：做圖（等比例）', '乙：做圖，等客戶回覆', '乙：做圖（等使用者確認後發佈）', '乙：整理報價等資料', '乙（等級 A）：做', '乙（主持人）：做', '說明：乙（等 甲）比較好', '# 我負責的部分\n乙（等 甲）：做', '乙（等 主持）：做', '乙（等 主持人）：做'):
            self.assertEqual(self.order(plan), ({}, False), plan)
        self.assertEqual(self.order('乙（等 甲）：做', idle=('甲',)), ({}, False))  # nothing to wait for
        self.assertEqual(self.order('甲（等 查）：a\n乙（等 甲）：b', checkers=('查',)), ({'乙': ['甲']}, False))  # nobody waits for who checks last
        self.assertEqual(self.order('查（等 甲）：看', checkers=('查',)), ({}, False))  # it waits for everyone anyway

    def test_what_cannot_be_followed(self):
        for plan in ('甲（等 乙）：a\n乙（等 甲）：b', '甲（等 乙）：a\n乙（等 丙）：b\n丙（等 甲）：c', '乙（等 乙）：a', '乙（等 小明）：a', '乙（等 甲、小明）：a', '丙（等 甲）：a\n乙（等 某人）：b'):
            self.assertEqual(self.order(plan, checkers=('查',)), ({}, True), plan)
        twins = [dict(id=x, name=n) for x, n in (('1', '甲'), ('2', '甲'), ('3', '乙'))]
        self.assertEqual(self.m.split_order('乙（等 甲）：a', twins, ['1', '2', '3'], None), ({}, True))  # which one is not known

    def test_a_long_note_never_loses_the_work(self):
        bots = [dict(id=n, name=n) for n in ('負責寫長篇文案的成員甲', '負責做所有圖片的成員乙', '負責剪接影片的成員丙')]
        said = '【派工】負責剪接影片的成員丙（等 負責寫長篇文案的成員甲、負責做所有圖片的成員乙 都完成後）：剪片'
        self.assertEqual(self.m.split_send_back(self.m.split_plain(said, bots), bots, '派工'), {'負責剪接影片的成員丙': '剪片'})
        self.assertEqual(self.m.split_plain('甲：寫\n  **乙**：做', bots), '甲：寫\n  **乙**：做')


if __name__ == '__main__': unittest.main()
