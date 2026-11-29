"""Basic Ruby text decoding into the public event-text normalizer."""
from .marshal import text
from renpylens_sdk import rgss3_text as shared
NAME, DYNAMIC, FORMAT = shared.NAME, shared.DYNAMIC, shared.FORMAT

def normalize(value, converted=False): return shared.normalize(text(value), converted)
def speaker(value): return shared.speaker(text(value))
def segment(raw, display=None, who='', values=None):
    return shared.segment(text(raw), text(display) if display is not None else None, text(who), values)
