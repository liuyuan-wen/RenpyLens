"""Private access state shared by the bridge and its tool handlers."""
from threading import Event, RLock
from renpylens_sdk.contracts import ServiceError


def normalize_access(values):
    access = values.get('agent_access_enabled') is True
    control = (access and values.get('agent_control_enabled') is True
               and values.get('agent_control_consent_version') == 2)
    return access, control


class AgentAccess:
    def __init__(self):
        self.lock = RLock()
        self.enabled = self.control = False
        self.generation = 0
        self.control_generation = 0
        self.cancelled = Event()
        self.cancelled.set()

    def update(self, values):
        with self.lock:
            enabled, control = normalize_access(values)
            if (enabled, control) != (self.enabled, self.control):
                self.control_generation += 1
            if enabled != self.enabled:
                self.cancelled.set()
                self.generation += 1
                self.cancelled = Event()
                if not enabled:
                    self.cancelled.set()
            self.enabled, self.control = enabled, control
            return self.generation

    def check(self, generation, *, control=False):
        with self.lock:
            if not self.enabled or generation != self.generation:
                raise ServiceError('AGENT_UNAVAILABLE', 'External AI access is unavailable')
            if control and not self.control:
                raise ServiceError('PERMISSION_DENIED', 'Game controls require permission in Settings')
