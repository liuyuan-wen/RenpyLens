"""A minimal settings provider: persistence always belongs to the kernel."""
from renpylens_sdk.contracts import ServiceError


class Plugin:
    def activate(self, context):
        self.configuration = context.require('kernel.configuration')
        context.provide('settings', {
            'settings.get':lambda _:self.configuration.call('snapshot'),
            'settings.patch':self.patch,
            'locale.get':lambda _:{'locale':'en_US', 'messages':{}},
        })

    def patch(self, params):
        snapshot = self.configuration.call('snapshot')
        for key, value in params['fields'].items():
            if key not in snapshot['values'] or key == 'version':
                raise ServiceError('INVALID_VALUE', 'Unknown or read-only setting: '+key)
            current = snapshot['values'][key]
            if current is not None and type(value) is not type(current):
                raise ServiceError('INVALID_VALUE', 'Invalid setting type: '+key)
            if key == 'ui_theme' and value not in ('dark', 'light', 'system'):
                raise ServiceError('INVALID_VALUE', 'Unknown theme')
        revision = params.get('expected_revision')
        return self.configuration.call('commit', {
            'fields':params['fields'], 'expected_revision':snapshot['revision'] if revision is None else revision,
        })
