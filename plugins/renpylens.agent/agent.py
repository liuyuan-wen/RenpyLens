"""Optional external AI component. Tool handlers stay private to this generation."""
import json
import sys
from pathlib import Path
from threading import RLock
from plugin_runtime.source_packages import official_root
from renpylens_sdk.contracts import ServiceError, validate
from .agent_access import AgentAccess, normalize_access
from .agent_server import AgentServer

def agent_protocol():
    candidates = []
    if getattr(sys, 'frozen', False):
        candidates.append(Path(sys._MEIPASS) / 'assets/plugin_development/protocol/agent-tools.json')
    candidates.append(official_root().parent / 'protocol/agent-tools.json')
    for candidate in candidates:
        if candidate.is_file():
            return json.loads(candidate.read_text('utf-8'))
    raise FileNotFoundError('Agent protocol resource is missing')


CONTRACT = agent_protocol()
TOOLS = CONTRACT['tools']


class AgentBridge:
    def __init__(self, host, context=None, observation=None):
        self.host = host
        self.context, self.observation = context, observation
        self.access = AgentAccess()
        self.server = None
        self.lock = RLock()
        self.closed = False
        self.values = None
        self.revision = -1
        self.handlers = {'host.capabilities': self.capabilities}
        self.subscriptions = []
        self.cleanups = []

    def register(self, tool, handler):
        """Register only declared tools; no service export."""
        if tool not in TOOLS or tool in self.handlers:
            raise ValueError('Unknown or duplicate Agent tool')
        self.handlers[tool] = handler
        def release():
            if self.handlers.get(tool) is handler:
                self.handlers.pop(tool)
        return release

    def capabilities(self, params):
        return {'status': 'available', 'protocol': 1,
                'host_version': self.host.configuration.snapshot()['values'].get('version', ''),
                'tools': sorted(self.handlers), 'control_enabled': self.access.control}

    def check(self, generation, *, control=False):
        self.access.check(generation, control=control)
        # Notifications may wait behind another observer. Admission reads the
        # committed values rather than granting from an observer's old snapshot.
        enabled, allowed = normalize_access(self.host.configuration.snapshot()['values'])
        if not enabled:
            raise ServiceError('AGENT_UNAVAILABLE', '')
        if control and not allowed:
            raise ServiceError('PERMISSION_DENIED', '')

    def dispatch(self, tool, params, generation):
        self.check(generation)
        if tool not in TOOLS:
            raise ServiceError('UNKNOWN_TOOL', '')
        spec = TOOLS[tool]
        try:
            validate(params, spec['params'], CONTRACT['$defs'])
        except ServiceError:
            raise ServiceError('INVALID_ARGUMENT', '') from None
        self.check(generation, control=spec['permission'] == 'control')
        handler = self.handlers.get(tool)
        if handler is None:
            raise ServiceError('PROVIDER_UNAVAILABLE', '')
        # Handler entry must follow admission, including queued requests.
        self.check(generation, control=spec['permission'] == 'control')
        result = handler(params)
        self.check(generation, control=spec['permission'] == 'control')
        try:
            validate(result, spec['result'], CONTRACT['$defs'])
        except ServiceError:
            raise ServiceError('AGENT_UNAVAILABLE', '') from None
        return result

    def configure(self, event=None):
        with self.lock:
            if self.closed:
                return
            if self.values is None or event is None:
                snapshot = self.host.configuration.snapshot()
                self.values, self.revision = snapshot['values'], snapshot['revision']
            elif event['revision'] > self.revision:
                self.values.update(event['fields'])
                self.revision = event['revision']
            else:
                return
            values = self.values
            generation = self.access.update(values)
            if self.access.enabled and self.server is None:
                try:
                    self._subscribe()
                    self.server = AgentServer(self.host.registry.config_dir,
                                              values.get('version', ''), self.dispatch, generation)
                except BaseException:
                    self.access.update({})
                    self._disable()
                    raise
            elif not self.access.enabled:
                self._disable()

    def _subscribe(self):
        if self.context is None or self.observation is None:
            return
        def observe(event, payload):
            with self.lock:
                if not self.access.enabled or self.closed:
                    return
                if event == 'session.text':
                    self.observation.publish(payload)
                elif event != 'session.message' or payload.get('message', {}).get('reason') == 'rollback':
                    self.observation.reset(event)
        for event in self.context.definition.subscribes:
            # Own these releases here; repeated permission toggles must not grow
            # the activation scope's deferred cleanup list.
            self.subscriptions.append(self.context.runtime.subscribe(
                self.context.id, event, lambda payload, event=event: observe(event, payload),
                borrowed=event == 'session.message'))

    def _disable(self):
        server, self.server = self.server, None
        if server:
            server.revoke()
        # Revoke transport before clearing observation and waking waiters.
        for release in self.subscriptions:
            release()
        self.subscriptions.clear()
        for clear in self.cleanups:
            clear()
        if server:
            server.close()

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.access.update({})
            self._disable()
            self.handlers.clear()
            self.cleanups.clear()
            if self.observation is not None:
                self.observation.close()


def activate(context, host):
    from .agent_observation import AgentObservation
    from .agent_queries import register_queries
    from .agent_control import register_control
    from .agent_characters import register_characters
    from .agent_workbench import register_workbench
    observation = AgentObservation()
    bridge = AgentBridge(host, context, observation)
    context.before_stop(bridge.close)
    context.defer(bridge.close)
    context.defer(register_queries(bridge, host, observation))
    context.defer(register_control(bridge, host))
    context.defer(register_characters(bridge, host, observation))
    context.defer(register_workbench(bridge, host))
    if set(TOOLS) != set(bridge.handlers):
        raise ValueError('Agent tool handlers differ from the public contract')
    context.defer(host.configuration.subscribe(bridge.configure))
    bridge.configure()
