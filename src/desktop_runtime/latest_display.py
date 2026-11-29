"""Coalesce display events before they enter Qt's queued signal stream."""
from threading import Lock


class LatestDisplay:
    event = '_latest_display'

    def __init__(self):
        self.lock=Lock()
        self.token=0
        self.pending=None
        self.values={}

    def offer(self, method, value):
        with self.lock:
            if method!='display':
                # Seal the preceding segment; config/font events must not
                # discard its latest page. Window binding can change during
                # the same session. Only a content reset invalidates old pages.
                self.pending=None
                if method == 'reset_content':self.values.clear()
                return method,value
            if self.pending is not None:
                self.values[self.pending]=value
                return None
            self.token+=1
            self.pending=self.token
            self.values[self.token]=value
            return self.event,self.token

    def take(self, token):
        with self.lock:
            value=self.values.pop(token,None)
            if token==self.pending:self.pending=None
            return value
