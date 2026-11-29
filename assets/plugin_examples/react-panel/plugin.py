"""Only the public SDK is needed by this process."""
from renpylens_sdk import CommandPlugin

class Plugin(CommandPlugin):
    def activate(self, context):
        context.provide('example.react-panel.inspect', {
            'measure': lambda p: {'characters':len(p['text']), 'words':len(p['text'].split())}
        })
