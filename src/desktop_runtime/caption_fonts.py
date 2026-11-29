"""Present the latest caption once its fonts are ready."""


class CaptionFontGate:
    def __init__(self, planner, prepare, present):
        self.planner, self.prepare, self.present = planner, prepare, present
        self.clear()

    def submit(self, payload, *, refresh=False):
        page = payload.get('visible_page')
        if page:
            previous = self.latest_page
            if previous and page[:2] == previous[:2] and page[2:] < previous[2:]:
                return
            self.latest_page = page
        self.caption = payload, refresh
        self.keys = self.planner.pending_for(lambda: self.prepare(payload))
        if not self.keys:
            self.caption = None
            self.present(payload, refresh)

    def plans_changed(self):
        if self.caption and self.keys.isdisjoint(self.planner.pending):
            self.replan()

    def replan(self):
        if self.caption:
            payload, refresh = self.caption
            self.submit(payload, refresh=refresh)
            return True
        return False

    def clear(self):
        self.caption = None
        self.keys = set()
        self.latest_page = None
