"""Independent settings snapshots updated through the public service/event contract."""
from copy import deepcopy
from core.events import Signal


class SettingsClient:
    def __init__(self, context, *, builtin_channel=None):
        self.service = context.require('settings')
        self.builtin_channel = builtin_channel
        snapshot = self.service.call('settings.get')
        self.values, self.revision = snapshot['values'], snapshot['revision']
        self.changed = Signal()
        context.subscribe('settings.changed', self._changed)

    def _changed(self, event):
        if event['revision'] <= self.revision: return
        self.values.update(deepcopy(event['fields']))
        self.revision = event['revision']
        self.changed.emit(deepcopy(event['fields']))

    def patch(self, fields, *, expected_revision=None):
        if callable(fields): fields = fields(deepcopy(self.values))
        params = {'fields': fields}
        if expected_revision is not None:
            params['expected_revision'] = expected_revision
        return self.service.call('settings.patch', params)
