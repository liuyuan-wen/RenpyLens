"""Transient display bounds; never change the sentence owned by translation/history."""
from collections import OrderedDict
from threading import RLock


class DialogueReveal:
    def __init__(self):
        self.states = OrderedDict()
        self.lock = RLock()

    @staticmethod
    def key(value):
        return (value.get('session_id'), value.get('graph_id'), value.get('state_version'))

    def observe(self, message):
        if 'reveal_source_end' not in message:
            return False
        key = self.key(message)
        current = message.get('current') or message.get('current_segment') or {}
        source = message.get('what') or current.get('display_text') or current.get('source')
        end = message['reveal_source_end']
        if (not all(key[:2]) or type(key[2]) is not int or not isinstance(source,str)
                or end is not None and (type(end) is not int or end < 0)):
            return False
        end = end if end is not None and end < len(source) else None
        seq = message.get('event_seq') or 0
        if type(seq) is not int:
            return False
        row = dict(source=source,node_id=message.get('node_id',''),end=end,seq=seq)
        with self.lock:
            previous = self.states.get(key)
            if previous and previous['seq'] > seq:
                return False
            self.states[key] = row
            self.states.move_to_end(key)
            while len(self.states) > 32:
                self.states.popitem(last=False)
            return previous is None or any(previous[k] != row[k] for k in ('source','node_id','end'))

    def project(self, page):
        if not page:
            return page
        with self.lock:
            row = self.states.get(self.key(page['story']))
        data = page.get('data') or {}
        nodes = {unit.get('binding',{}).get('node_id') for unit in page['story'].get('units',())
                 if unit.get('role') == 'dialogue'} - {None,''}
        if (not row or data.get('what') != row['source'] or
                nodes and row['node_id'] and row['node_id'] not in nodes):
            return page
        return dict(page,data=dict(data,reveal_source_end=row['end']))
