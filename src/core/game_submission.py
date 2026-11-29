"""Admission for requests that send text from the live game."""
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Lock

from plugin_runtime.external import external_call_guard
from renpylens_sdk.contracts import ServiceError

game_submission = ContextVar('game_submission', default=None)
PAUSED = 'GAME_TRANSLATION_PAUSED'


@dataclass(frozen=True)
class Submission:
    control: 'GameSubmission'
    state: tuple[int, bool]

    @property
    def allowed(self):
        return not self.state[1] and self.control.state == self.state

    def run(self, operation, *args, **kwargs):
        token = game_submission.set(self)
        guard_token = external_call_guard.set(_check_external_submission)
        try:
            return operation(*args, **kwargs)
        finally:
            external_call_guard.reset(guard_token)
            game_submission.reset(token)


class GameSubmission:
    def __init__(self):
        self._lock = Lock()
        self._state = (0, False)

    @property
    def state(self):
        with self._lock:
            return self._state

    @property
    def paused(self):
        return self.state[1]

    def set_paused(self, paused):
        with self._lock:
            revision, current = self._state
            if current == paused:
                return None
            self._state = (revision + 1, paused)
            return Submission(self, self._state)

    def capture(self):
        current = game_submission.get()
        return current if current and current.control is self else self.current()

    def current(self):
        return Submission(self, self.state)


def game_submission_allowed():
    current = game_submission.get()
    return current is None or current.allowed


def check_game_submission():
    if not game_submission_allowed():
        raise ServiceError(PAUSED, 'Game translation submission paused')


def _check_external_submission(method, params):
    sends_text = method == 'translate' or (
        method == 'service' and params.get('service') == 'builtin.channel'
        and params.get('method') == 'operation.start' and params['params'].get('method') == 'infer'
    )
    if sends_text:
        check_game_submission()


def submission_paused(error):
    return getattr(error, 'code', None) == PAUSED
