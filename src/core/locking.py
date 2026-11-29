"""Serialize commands that change the active application scope."""
from functools import wraps


def state_operation(method):
    @wraps(method)
    def run(self, *args, **kwargs):
        with self.state_lock:
            return method(self, *args, **kwargs)
    return run
