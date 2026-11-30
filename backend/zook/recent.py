# -*- coding: utf-8 -*-
"""#368: the sidebar puts the Bot (or group) with the newest message at the top of its part.

A new message is one the person sent, or a reply that finished (scheduled and background ones too); a Bot's own greeting
(#377) is not. Opening, switching
or reading a conversation changes nothing. The order is the order of store.data['bots'] / ['groups'], which drag and drop
(arrange_bots) also sets, so a dragged Bot stays where it was put until its next message. Pinned Bots stay on top
(the sidebar draws them first) and among themselves follow their newest message too. Bots never change part."""

RECENT_FLAG = 'recentFirstV1'


def _counts(m):
    return isinstance(m, dict) and not m.get('greeting') and (m.get('role') == 'user' or (m.get('role') == 'assistant' and m.get('status') == 'completed'))


def recent_counts(data, cache=None):
    """How many messages each Bot and group has that count as new: sent by the person, or a finished reply.
    Summed over all of an owner's conversations, so which one is open does not matter. cache: a conversation whose
    list, length and last twelve messages did not change is not counted again (a reply finishes at the end)."""
    counts, seen = {}, {}
    for key, _, messages, _ in chat_conversations(data):  # chatfiles.py
        mark = (id(messages), len(messages), tuple((m.get('id'), m.get('status'), m.get('role')) if isinstance(m, dict) else None for m in messages[-12:]))
        hit = (cache or {}).get(key)
        n = hit[1] if hit and hit[0] == mark else sum(1 for m in messages if _counts(m))
        seen[key] = (mark, n)
        counts[key[0]] = counts.get(key[0], 0) + n
    if cache is not None: cache.clear(); cache.update(seen)
    return counts


def _when(text):
    try: return datetime.datetime.fromisoformat(str(text).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError): return None


def recent_last_at(data):
    """The time of each owner's newest message that counts (its createdAt)."""
    last = {}
    for key, _, messages, _ in chat_conversations(data):
        for m in messages:
            if not _counts(m): continue
            at = _when(m.get('createdAt'))
            if at is not None and at > last.get(key[0], float('-inf')): last[key[0]] = at
    return last


def recent_start(store):
    """At load. Data from before #368 (kept in the order it was dragged into) is put once in order of each Bot's and group's
    newest message; ones without any message go last, in their old order. Then what counts now is remembered."""
    settings = store.data['settings']
    if not settings.get(RECENT_FLAG):
        last = recent_last_at(store.data)
        for kind in ('bots', 'groups'):
            items = store.data.get(kind) or []
            dated = sorted([x for x in items if x.get('id') in last], key=lambda x: -last[x['id']])  # stable: equal times keep their order
            items[:] = dated + [x for x in items if x.get('id') not in last]
        settings[RECENT_FLAG] = True
    store._recent_cache = {}; store._recent_counts = recent_counts(store.data, store._recent_cache)


def recent_bump(store):
    """Lock held, at every save. A Bot or group with more messages that count than last time moves to the top of its list.
    Fewer (a message or conversation deleted, a reply taken back to be done again) only updates the count."""
    before = store.__dict__.get('_recent_counts')
    now = recent_counts(store.data, store.__dict__.setdefault('_recent_cache', {}))
    store._recent_counts = now
    if before is None: return
    for kind in ('groups', 'bots'):
        items = store.data.get(kind) or []
        up = [x for x in items if now.get(x.get('id'), 0) > before.get(x.get('id'), 0)]
        if up: items[:] = up + [x for x in items if all(x is not y for y in up)]
