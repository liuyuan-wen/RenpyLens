"""Incremental numbered translations. All emitted text is provisional."""
import re
import threading
import time


from renpylens_sdk.translation_types import TranslationProgress
from renpylens_sdk.names import translation_body
from renpylens_sdk.translation_quality import stream_output_issue
from renpylens_sdk.typography import strip_styles


def numbered_prefixes(text, labels=None):
    """Use expected speaker metadata to distinguish labels from bracketed prose."""
    prefixes = []
    for match in re.finditer(r'\[(\d+)\][ \t]*', text):
        number = int(match[1])
        start = match.start()
        speaker = re.search(r'\[([^\[\]\r\n]+)\][ \t]*$', text[:start])
        separated = speaker and (speaker.start() == 0 or text[speaker.start() - 1].isspace())
        if speaker and not speaker[1].isdigit() and (labels is None or separated or (
                1 <= number <= len(labels) and speaker[1] == labels[number - 1])):
            start = speaker.start()
        prefixes.append((number, start, match.end()))
    return prefixes


def visible_stream_text(text, *, pending=True, keep_styles=False):
    """Hide unfinished metadata without discarding ordinary bracketed prose."""
    text = translation_body(text)
    text = re.sub(r'<(think|thought)>.*?</\1>|\[reasoning\].*?\[/reasoning\]', '',
                  text, flags=re.I | re.S)
    text = re.split(r'<(?:think|thought)>|\[reasoning\]', text, flags=re.I)[0]
    # A token, engine tag or next numbered prefix can span network chunks.
    text = re.sub(r'⟦[^⟧]*$|\{[^}]*$|<[^>]*$', '', text)
    if pending:
        text = re.sub(r'\[[^\[\]\r\n]*\](?:[ \t]*\[\d*)?$|\[[^\]\r\n]*$', '', text)
    return (text if keep_styles else strip_styles(text, pending=pending)).strip()


class StreamOutputLimit(Exception):
    def __init__(self, prefix, index, reason):
        super().__init__(reason)
        self.prefix, self.index, self.reason = prefix, index, reason


class NumberedTranslationStream:
    def __init__(self, count, emit, labels=None, *, sources=None):
        self.count = count
        self.emit = emit
        self.labels = labels
        self.sources = sources
        self.raw = ""
        self.previous = {}

    def feed(self, chunk, *, final=False):
        self.raw += chunk
        text = re.sub(r'<(think|thought)>.*?</\1>|\[reasoning\].*?\[/reasoning\]', '',
                      translation_body(self.raw), flags=re.I | re.S)
        text = re.split(r'<(?:think|thought)>|\[reasoning\]', text, flags=re.I)[0]
        matches = numbered_prefixes(text, self.labels)
        seen, snapshots = set(), {}
        limit = None
        for position, match in enumerate(matches):
            index = match[0] - 1
            if not 0 <= index < self.count:
                continue
            if index in seen:
                snapshots[index] = ("", "reset")
                continue
            seen.add(index)
            bounded = position + 1 < len(matches)
            end = matches[position + 1][1] if bounded else len(text)
            value = text[match[2]:end]
            complete = bounded or final
            value = value.strip() if complete else visible_stream_text(value, keep_styles=True)
            issue = stream_output_issue(self.sources[index], value, partial=not complete) if self.sources else ''
            if issue:
                snapshots[index] = ('', 'reset')
                if not complete:
                    limit = StreamOutputLimit(text[:match[1]], index, issue)
            else:
                snapshots[index] = (value, "boundary" if complete else "partial")
        # One-item fallbacks may omit the prefix; only expose them at EOF.
        if final and not matches and self.count == 1:
            snapshots[0] = (visible_stream_text(text, keep_styles=True), "boundary")
        elif not matches and self.count == 1 and self.sources:
            issue = stream_output_issue(self.sources[0], visible_stream_text(text, keep_styles=True))
            if issue:
                snapshots[0] = ('', 'reset')
                limit = StreamOutputLimit('', 0, issue)
        for index, snapshot in snapshots.items():
            if self.previous.get(index) != snapshot:
                self.emit(TranslationProgress(index, *snapshot))
        self.previous = snapshots
        if limit:
            raise limit

    def reset(self):
        for index in self.previous:
            self.emit(TranslationProgress(index, "", "reset"))
        self.raw = ""
        self.previous = {}


class ProgressThrottle:
    """Deliver the first snapshot immediately, coalescing subsequent updates."""
    def __init__(self, emit):
        self.emit = emit
        self.lock = threading.RLock()
        self.timer = None
        self.last = 0.0
        self.pending = None
        self.closed = False

    def __call__(self, event):
        if event.state == "partial" and not event.text:
            return
        with self.lock:
            if self.closed:
                return
            self.pending = event
            delay = .05 - (time.monotonic() - self.last)
            if event.state != "partial" or delay <= 0:
                self._flush()
            elif self.timer is None:
                self.timer = threading.Timer(delay, self._flush)
                self.timer.daemon = True
                self.timer.start()

    def _flush(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
                self.timer = None
            if not self.closed and self.pending is not None:
                event, self.pending = self.pending, None
                self.last = time.monotonic()
                self.emit(event)

    def close(self):
        with self.lock:
            self.closed = True
            if self.timer:
                self.timer.cancel()
                self.timer = None
            self.pending = None
