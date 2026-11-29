"""A source plugin using only the public SDK and JSON contracts."""
import time
from renpylens_sdk import TranslationResult
from renpylens_sdk.contracts import ServiceError


def localize(text): return 'localized '+text


class Plugin:
    def activate(self, context):
        self.context = context
        self.received = ''
        context.subscribe('example.host.changed',self.receive)
        context.provide('example.conformance',{
            'echo':lambda p:p['text'], 'wait':self.wait, 'fail':self.fail,
            'callback':lambda p:context.require('example.host').call('echo',p),
            'emit':lambda p:context.emit('example.conformance.changed',p),
            'received':lambda p:self.received})
        context.defer(lambda:context.log('Resources released'))

    def receive(self, payload): self.received = payload['text']

    def wait(self, params):
        deadline = time.monotonic()+2
        while time.monotonic()<deadline:
            self.context.check_cancelled()
            time.sleep(.01)
        return params['text']

    @staticmethod
    def fail(params): raise ServiceError('EXAMPLE_ERROR','Example failure')

    def translate_batch(self, entries, context):
        return [TranslationResult(entry.id,localize(entry.source)) for entry in entries]
