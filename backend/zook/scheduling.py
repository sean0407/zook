# Schedules: sending each one when its time comes, and keeping its history. Loaded by backend/server.py into one shared namespace.
SINCE_AHEAD = datetime.timedelta(hours=2)  # a last run later than this from now was written while the clock was wrong


class WaitsForUser(Busy): pass  # not busy: something there is still the user's to decide


class Scheduling:
    def run_schedule(self, item, inventory, extra=''):
        """Send a schedule's message now and add it to the schedule's history. Returns None when sent,
        or the reason it could not be. Raises Busy when the Bot or group is working on something else. Lock held."""
        run = dict(kind='group' if item.get('groupId') else 'bot', targetId=item.get('groupId') or item.get('botId'), status='running')
        try:
            if item.get('groupId'):
                group = self.store.find('groups', item['groupId'])
                if not group:  # #452: as a Bot gone (#440), paused and said once
                    item['on'] = False
                    raise RuntimeError('群組已刪除，排程「%s」已暫停。' % schedule_title(item))
                if group['status'] == 'running': raise Busy('群組正在討論，等討論結束再執行。')
                open_tasks = task_undecided(group)
                if open_tasks: raise WaitsForUser('群組裡還有 %d 項工作等你決定，決定後才會執行這個排程。' % open_tasks)
                run['runId'] = self.post_group_message(group, item['content'] + extra, author='排程', origin='trigger' if extra else 'schedule')
                run['messageId'] = next(m['id'] for m in reversed(group['messages']) if m['role'] == 'user')
            else:
                bot = self.store.find('bots', item.get('botId'))
                if not bot and joining(self.store, item.get('botId')): raise Busy('正在換成同步資料夾的內容，稍後再執行。')  # #452: back in a moment
                if not bot:  # #440: deleted here or on another Mac. Paused, so it is said once and not each time it comes due; turned on again by hand
                    item['on'] = False
                    raise RuntimeError('Bot 已刪除，排程「%s」已暫停。' % schedule_title(item))
                run['chatId'] = schedule_chat(bot)
                run['jobId'] = self.send_to_bot(bot, item['content'] + extra + (QUIET_NOTE if item.get('quiet') else ''), inventory, author='排程', chat_id=run['chatId'], origin='trigger' if extra else 'schedule')['id']
                run['messageId'] = next(m['id'] for m in reversed(chat_messages(bot, run['chatId'])) if m['role'] == 'user')
        except Busy: raise
        except (ValueError, RuntimeError) as exc:
            run.update(status='failed', reason=str(exc)[:300])
        schedule_add_run(item, run)
        if run['status'] == 'failed': self.notify_run(run, '失敗：' + run['reason'])
        return run.get('reason')

    def settle_schedule_runs(self):
        """Finish the history entries of schedules whose reply has come in. Lock held."""
        store = self.store
        for item in store.data['schedules']:
            for run in item.get('runs') or []:
                if run.get('status') != 'running': continue
                if run.get('kind') == 'group':
                    group = store.find('groups', run.get('targetId'))
                    if group and group.get('runId') == run.get('runId'): continue  # still discussing
                    if not run.get('ended') and self._still_resuming((group or {}).get('taskRun')): continue
                    ended = run.pop('ended', None)
                    outcome = tuple(ended if isinstance(ended, (list, tuple)) and len(ended) == 3 and all(isinstance(x, str) for x in ended) else ('failed', 'Zook 關閉或重新啟動時討論還沒做完。' if group else '群組已刪除。', ''))  # groupsaid.py group_outcome
                else:
                    job = store.find('jobs', run.get('jobId'))
                    if job and (job['status'] == 'running' or not job.get('resumedBy') and self._still_resuming(job)): continue
                    if job and job['status'] == 'completed': outcome = ('done', '', job.get('content') or '')
                    elif job and job['status'] == 'cancelled': outcome = ('failed', '回覆被停止了。', '')
                    else: outcome = ('failed', (job or {}).get('error') or '找不到這次的回覆。', '')
                if run.get('approvalExpired') and outcome[0] == 'done': outcome = ('done', '有動作等你核准超過 24 小時，視為拒絕。', outcome[2])
                run.update(status=outcome[0], reason=outcome[1], summary=outcome[2][:300], finishedAt=NOW())
                if outcome[0] == 'failed': item.update(lastStatus='failed', lastError=outcome[1])
                if outcome[0] == 'done' and item.get('quiet') and run.get('kind') != 'group' and not outcome[1] and is_quiet_reply(outcome[2]):
                    run['quiet'] = True; store.save(); continue  # nothing new: it is in the history, and nobody is interrupted
                self.notify_run(run, first_sentence(outcome[2]) or '已完成。' if outcome[0] == 'done' else '失敗：' + outcome[1])
                store.save()

    def _still_resuming(self, thing):
        """Cut off by a restart, and Zook has not looked yet whether it goes on by itself (resume.py)."""
        return isinstance(thing, dict) and bool(thing.get('interrupted')) and not thing.get('resumeSeen') and not self.__dict__.get('resumed')

    def schedule_broken(self, item):
        """Lock held. One schedule whose saved settings cannot be read is turned off and said; the others go on."""
        why = '這個排程的設定不完整，已先關閉。請打開它重新設定後再啟用。'
        item.update(on=False, lastAt=NOW(), lastStatus='failed', lastError=why); item.pop('held', None)
        if not isinstance(item.get('runs'), list): item.pop('runs', None)
        run = schedule_add_run(item, dict(kind='group' if item.get('groupId') else 'bot', targetId=item.get('groupId') or item.get('botId'), status='failed', reason=why))
        self.notify_run(run, '失敗：' + why); self.store.save()

    def run_schedules(self, now=None):
        """Send every schedule whose time has come. Runs a few times a minute while Zook is open."""
        now = now or datetime.datetime.now(); store = self.store
        def waiting():
            for item in store.data['schedules']:
                if not item.get('on') or (item.get('trigger') or 'time') != 'time': continue
                try:
                    if item.get('since', '') > (now + SINCE_AHEAD).isoformat(): item['since'] = now.isoformat()  # the clock was ahead when it was written
                    due = schedule_last_due(item, now); late = bool(due) and due.isoformat() > item.get('since', '')
                except (KeyError, TypeError, ValueError, AttributeError): self.schedule_broken(item); continue
                if late: yield item, due
        with store.lock:
            self.settle_schedule_runs()
            if not list(waiting()): return
        inventory = inventory_for(store)
        def handled(item, due, status, error=''):
            item.pop('held', None)
            item.update(since=due.isoformat(), lastAt=NOW(), lastStatus=status, lastError=error)
            if item.get('repeat') == 'once': item.update(on=False, **({} if status == 'failed' else dict(done=True)))  # finished either way; one that failed shows why (#440)
        with store.lock:
            for item, due in list(waiting()):
                late = (now - due).total_seconds()
                missed = None
                if late > 86400 or (late > 180 and not item.get('catchUp', True) and not item.get('held')): missed = '到時間時 Zook 沒有開著。'
                else:
                    try: problem = self.run_schedule(item, inventory)
                    except Busy as exc:
                        item['held'] = True  # the Bot or group is busy with something else: try again shortly
                        if late > 6 * 3600: missed = '群組裡的工作一直等你決定，這次沒有執行。' if isinstance(exc, WaitsForUser) else '一直在忙，這次沒有執行。'
                        else: continue
                    except (KeyError, TypeError, AttributeError): self.schedule_broken(item); continue
                if missed:
                    run = schedule_add_run(item, dict(kind='group' if item.get('groupId') else 'bot', targetId=item.get('groupId') or item.get('botId'), status='missed', reason=missed))
                    self.notify_run(run, '錯過：' + missed)
                    handled(item, due, 'missed', missed); continue
                handled(item, due, 'failed' if problem else 'sent', problem or '')
            store.save()

    def schedule_loop(self):
        wait = float(os.environ.get('ZOOK_SCHEDULE_TICK') or 15)
        while True:
            time.sleep(wait)
            for step in (lambda: save_again(self.store), self.run_schedules, self.run_triggers, self.sync_tick, lambda: live_tidy(self), lambda: bg_sweep(self), lambda: usage_detect_tick(self), lambda: backup_tick(self), lambda: remote_keep(self)):  # 自動偵測使用量: usagewatch.py
                try: step()
                except Exception: pass
            try:
                with self.store.lock:
                    sweep_uploads(self.store); sweep_previews_later(self.store)  # attachments never sent, once an hour even when nothing replies (uploadkeep.py)
                    if time.monotonic() - self.store.__dict__.get('_chat_swept', 0) >= CHAT_SWEEP_EVERY: self.store.save_chats()  # the once-a-minute look happens even when nothing else saves
            except Exception: pass


def joining(store, bot_id):
    """#452: a 取代 join set this Mac's Bots aside and the first round, which brings them back from the folder, has not been yet.
    A round that fails is tried again; waited for a few minutes at most: one that never comes pauses the schedule as a Bot gone does (#440). Lock held."""
    state = store.data.get('sync') or {}
    if not state.get('folder') or state.get('lastAt') or sync_moved(store, state): return False
    aside = next((b for b in store.data.get('deletedBots') or [] if isinstance(b, dict) and b.get('id') == bot_id and not b.get('recovered')), None)
    try: return bool(aside) and 0 <= (datetime.datetime.fromisoformat(NOW()) - datetime.datetime.fromisoformat(aside.get('deletedAt'))).total_seconds() < JOIN_WAIT  # #463: never from the future
    except (TypeError, ValueError): return False
JOIN_WAIT = 600


def number_same_schedule(store, record):
    """#299 (#166③): a new schedule for the same Bot or group, at the same time and with the same content as one already there is
    called 「整理信件（2）」、「（3）」…, as a group with a name already in use is; a name of its own gets the number too. Lock held."""
    key = lambda x: tuple(str(x.get(k) or '') for k in ('botId', 'groupId', 'content', 'trigger', 'repeat', 'time', 'watchFolder', 'mailFrom', 'mailSubject')) + (
        x.get('date') if x.get('repeat') == 'once' else '', x.get('day') if x.get('repeat') == 'monthly' else '')  # the fields, not the words: two folders may share a name
    others = [x for x in store.data['schedules'] if x is not record and x.get('id') != record.get('id')]
    same = sum(key(x) == key(record) for x in others)
    if not same: return record
    title, taken = schedule_title(record), {schedule_title(x) for x in others}
    base = title.rstrip('…')  # unnamed and long: the first words, without the 「…」
    n = same + 1  # the third of its kind is （3）, whatever the others are called
    while (base[:SCHEDULE_NAME_MAX - len('（%d）' % n)] + '（%d）' % n) in taken: n += 1
    record['name'] = base[:SCHEDULE_NAME_MAX - len('（%d）' % n)] + '（%d）' % n
    return record
