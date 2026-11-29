"""Native visual novel resource readers and script indexes."""
import os
import sys


ENGINE_EXPERIMENTAL_CAPTURE = 'luna_compat'
EXPERIMENTAL_CAPTURE_PROFILE_ENV = 'RENPYLENS_EXPERIMENTAL_CAPTURE_PROFILE'


def experimental_capture_enabled():
    return (sys.platform == 'win32' and not getattr(sys, 'frozen', False)
            and bool(os.environ.get(EXPERIMENTAL_CAPTURE_PROFILE_ENV)))
