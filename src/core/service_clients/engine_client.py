"""Workflow adapter for engine descriptors, scans and scoped native handles."""
from dataclasses import asdict
from engine_adapters import EngineAdapter, EngineCapabilities, GameTarget


def hook_options(options):
    values = asdict(options)
    values.pop('guest_sources', None)
    return values


class EngineClient:
    def __init__(self, context):
        self.service = context.require('engines')
        self.receivers = {}
        context.subscribe('engines.packet', self.receive)
    def receive(self, event):
        receive = self.receivers.get(event['handle'])
        if receive: receive(event['packet'])
    def detect(self, path):
        value = self.service.call('detect', {'path':path})
        return GameTarget(**{**value,'capabilities':EngineCapabilities(**value['capabilities'])}) if value else None
    def adapter(self, engine):
        descriptor = self.service.call('describe', {'engine':engine})
        def invoke(method, game, **params):
            return self.service.call(method, {'target':asdict(game), **params})
        def scan(game, on_chunk, check, is_cancelled, on_progress):
            def progress(event):
                check()
                if 'items' in event: on_chunk(event['items'])
                else: on_progress(event['done'],event['total'],event['message'])
            return self.service.call('scan', {'target':asdict(game)}, on_progress=progress)
        def bridge(game, session_id, receive, count):
            handle = invoke('bridge.create', game, session_id=session_id, prefetch_count=count)['handle']
            self.receivers[handle] = receive
            return ProcessClient(self.service, handle, lambda:self.receivers.pop(handle, None))
        def attach(game, options, pid):
            result = invoke('attach', game, options=hook_options(options), pid=pid)
            return ProcessClient(self.service, result['handle']) if result else None
        def prefetch(game, count, *, policy=None):
            # The engines provider owns its authenticated native policy.
            # This local compatibility argument never crosses JSON IPC.
            return lambda message:invoke('lookahead', game, count=count(), message=message)
        functions = {'detect':None, 'install':lambda game,options:invoke('install',game,options=hook_options(options)),
            'uninstall':lambda game:invoke('uninstall',game), 'scan':scan, 'bridge_factory':bridge,
            'attach':attach, 'launch_environment':lambda game:invoke('environment',game),
            'character_scan':lambda game:invoke('characters',game), 'prefetch_provider':prefetch}
        values = {**descriptor, 'capabilities':EngineCapabilities(**descriptor['capabilities'])}
        for name,handler in functions.items(): values[name] = handler if descriptor.get(name) else None
        return EngineAdapter(**values)


class ProcessClient:
    def __init__(self, service, handle, release=lambda:None):
        self.service, self.handle, self.release = service, handle, release
        self.closed = False
    def command(self, operation, **values):
        return self.service.call('process', {'handle':self.handle, 'operation':operation,'values':values})
    def snapshot(self): return self.command('status')
    @property
    def pid(self): return self.command('status')['pid']
    @property
    def connected(self): return self.command('status')['connected']
    def poll(self): return self.command('status')['exit_code']
    def start(self, executable, **kwargs): return self.command('start', executable=executable, **kwargs)
    def presentation(self, message): return self.command('presentation', message=message)
    @property
    def prefetch_count(self): raise AttributeError('prefetch_count is write only')
    @prefetch_count.setter
    def prefetch_count(self, count): self.command('prefetch', count=count)
    def close(self):
        if not self.closed:
            self.closed = True
            try: self.command('close')
            finally: self.release()
