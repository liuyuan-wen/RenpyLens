"""Incremental numbered translations. All emitted text is provisional."""
import re
import threading
import time


from renpylens_sdk.translation_types import TranslationProgress
from renpylens_sdk.names import translation_body
from renpylens_sdk.translation_quality import stream_output_issue
from renpylens_sdk.typography import strip_styles


_NUMBER = re.compile(r'\[([cp]?)(\d+)\]')
_SPEAKER_SLOT = re.compile(r'\[([^\[\]\r\n]*)\]')
_OPEN_REASONING = {'<think>': '</think>', '<thought>': '</thought>', '[reasoning]': '[/reasoning]'}
_MARKUP = re.compile(r'</?names(?=>|\s)|</?(?:think|thought)>|\[/?reasoning\]', re.I)
_NAME_TAGS = ('<names>', '</names>')
_MARKUP_TAGS = (*_OPEN_REASONING, *_OPEN_REASONING.values(), *_NAME_TAGS)
_MARKUP_TAILS = frozenset(tag[:size] for tag in _MARKUP_TAGS for size in range(1, len(tag)))
_MARKUP_LOOKBEHIND = max(map(len, _MARKUP_TAILS))
_RESPONSE_METADATA = re.compile(
    r'<names\b[^>]*>.*?</names\s*>|<(think|thought)>.*?</\1>|\[reasoning\].*?\[/reasoning\]', re.I | re.S)


def _prefix_start(text, start, number, labels):
    # A label may end on the line immediately above its number.
    end = start - int(start > 0 and text[start - 1] == '\n')
    while end and text[end - 1] in ' \t':
        end -= 1
    if end == 0 or text[end - 1] != ']':
        return start
    speaker = text.rfind('[', 0, end - 1)
    if speaker < 0:
        return start
    label = text[speaker + 1:end - 1]
    if not label or _NUMBER.fullmatch(text[speaker:end]) or any(c in label for c in ']\r\n'):
        return start
    if (labels is None or speaker == 0 or text[speaker - 1].isspace()
            or 1 <= number <= len(labels) and label == labels[number - 1]):
        return speaker
    return start


def _numbered_boundary(text, match, number, count, labels, source, body_start):
    if not 1 <= number <= count:
        return None
    start = _prefix_start(text, match.start(), number, labels)
    line_start = text.rfind('\n', 0, start) + 1
    if not text[line_start:start].strip():
        return number, start
    # Compact output can attach the next number or speaker to the previous
    # sentence. A bare number surrounded by prose spaces stays in the body.
    if source and text[body_start:match.start()].count(match[0]) < source.count(match[0]):
        return None
    if start != match.start() or not text[start - 1].isspace():
        return number, start
    if text[line_start:start].rstrip().endswith(('.', '!', '?', '。', '！', '？')):
        return number, start
    return None


def _numbered_record(text, match, count, labels, source, body_start, *, final, history=False):
    number_start, end = match.span()
    slot = _SPEAKER_SLOT.match(text, end)
    unfinished = not final and (end == len(text) or re.fullmatch(r'\[[^\[\]\r\n]*', text[end:]))
    line_start = text.rfind('\n', 0, number_start) + 1
    starts_line = not text[line_start:number_start].strip()
    if not history and match[1] == 'p':
        if starts_line and text[body_start:number_start].count(match[0]) >= source.count(match[0]):
            if unfinished and not slot:
                return None, number_start, None
            return None, number_start, slot.end() if slot else end
        return None
    number = int(match[2])
    if (slot or unfinished) and starts_line and 1 <= number <= count:
        return number, number_start, slot.end() if slot else None
    boundary = _numbered_boundary(text, match, number, count, labels, source, body_start)
    if boundary is None:
        return None
    number, start = boundary
    if start == match.start():
        if slot:
            end = slot.end()
        elif unfinished:
            return number, start, None
    return number, start, end


def numbered_speaker(prefix):
    number = _NUMBER.match(prefix)
    match = (_SPEAKER_SLOT.match(prefix, number.end()) if number else _SPEAKER_SLOT.match(prefix))
    return match[1].strip() if match else ''


def numbered_response_frames(text, labels, sources):
    """Separate complete-batch restarts without reading headers from metadata."""
    masked = _RESPONSE_METADATA.sub(lambda match: re.sub(r'[^\n]', ' ', match[0]), text)
    count = len(sources)
    expected = set(range(1, count + 1))
    seen, starts = set(), [0]
    for number, start, _ in numbered_prefixes(masked, labels, sources):
        if number == 1 and seen == expected and (count > 1 or
                re.search(r'</names\s*>', text[starts[-1]:start], re.I)):
            starts.append(start)
            seen.clear()
        if number is not None:
            seen.add(number)
    return [text[start:end] for start, end in zip(starts, [*starts[1:], len(text)])]


def leading_separator_width(source, text, *, pending=False):
    """Locate a stray comma or period before a normal sentence."""
    original = source.lstrip(' \t\r\n\'"“‘「『')
    if not original or not original[0].isalpha() or not text or text[0] not in ',.，。':
        return 0
    rest = text[1:].lstrip(' \t')
    if (rest and rest[0].isalpha()) or (pending and not rest):
        return len(text) - len(rest)
    return 0


def numbered_prefixes(text, labels=None, sources=None, *, history=False):
    """Find record boundaries using the same rules as incremental parsing."""
    count = len(labels) if labels is not None else len(sources) if sources is not None else float('inf')
    prefixes = []
    previous = None
    body_start = 0
    scan = 0
    while match := _NUMBER.search(text, scan):
        scan = match.end()
        boundary = _numbered_record(text, match, count, labels,
                                    sources[previous - 1] if sources and previous else '', body_start,
                                    final=True, history=history)
        if boundary is None:
            continue
        number, start, end = boundary
        scan = end
        while end < len(text) and text[end] in ' \t':
            end += 1
        prefixes.append((number, start, end))
        previous = number
        body_start = end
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
        text = re.sub(r'\[[^\[\]\r\n]*\](?:[ \t]*\[[cp]?\d*)?$|\[[^\]\r\n]*$', '', text)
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
        self._clear()

    def _clear(self):
        self._text = ''
        self._scan = 0
        self._has_prefix = False
        self._previous_number = None
        self._body_start = 0
        self._active = None
        self._seen = {}
        self._markup_tail = ''
        self._reasoning_end = ''
        self._appendix = False
        self._revision = False
        self.previous = {}

    def _clean_chunk(self, chunk, final):
        if self._appendix or self._revision:
            return ''
        text = self._markup_tail + chunk
        self._markup_tail = ''
        if '<' not in text and '[' not in text:
            return '' if self._reasoning_end else text
        start = max(0, len(text) - _MARKUP_LOOKBEHIND)
        tail = max(text.rfind('<', start), text.rfind('[', start))
        if tail != -1 and (suffix := text[tail:].lower()) in _MARKUP_TAILS:
            if not final:
                self._markup_tail = text[tail:]
                text = text[:tail]
            elif any(tag.startswith(suffix) for tag in _NAME_TAGS):
                text = text[:tail]

        visible = []
        cursor = 0
        for match in _MARKUP.finditer(text):
            token = match[0].lower()
            if not self._reasoning_end:
                visible.append(text[cursor:match.start()])
            if token in ('<names', '</names'):
                self._appendix = True
                return ''.join(visible)
            if self._reasoning_end:
                if token == self._reasoning_end:
                    self._reasoning_end = ''
            elif token in _OPEN_REASONING:
                self._reasoning_end = _OPEN_REASONING[token]
            else:
                visible.append(match[0])
            cursor = match.end()
        if not self._reasoning_end:
            visible.append(text[cursor:])
        return ''.join(visible)

    def _snapshot(self, end, complete, snapshots):
        if self._active is None:
            return None
        index, start, body = self._active
        value = self._text[body:end]
        if complete and self._appendix and end == len(self._text):
            tail = value.rfind('<')
            if tail >= 0 and any(tag.startswith(value[tail:].lower()) for tag in _NAME_TAGS):
                value = value[:tail]
        if complete or not any(marker in value for marker in '[<{⟦'):
            value = value.strip()
        else:
            value = visible_stream_text(value, keep_styles=True)
        if self.sources:
            value = value[leading_separator_width(self.sources[index], value, pending=not complete):]
        issue = stream_output_issue(self.sources[index], value, partial=not complete) if self.sources else ''
        snapshots[index] = ('', 'reset') if issue else (value, 'boundary' if complete else 'partial')
        if issue == 'merged_batch_records' or (issue and not complete):
            return StreamOutputLimit(self._text[:start], index, issue)

    def feed(self, chunk, *, final=False):
        visible = self._clean_chunk(chunk, final)
        if not visible and not final:
            return
        self._text += visible
        text = self._text
        snapshots = {}
        scan = self._scan
        pending = None
        while match := _NUMBER.search(text, scan):
            scan = match.end()
            source = self.sources[self._previous_number - 1] if self.sources and self._previous_number else ''
            boundary = _numbered_record(text, match, self.count, self.labels, source, self._body_start, final=final)
            if boundary is None:
                continue
            self._has_prefix = True
            number, start, end = boundary
            if end is None:
                pending = (match.start(), start)
                break
            scan = end
            self._previous_number = number
            self._body_start = scan
            if number is None:
                if self._active is not None:
                    snapshots[self._active[0]] = ('', 'reset')
                    self._active = None
                continue
            self._snapshot(start, True, snapshots)
            if number == 1 and self.count > 1 and len(self._seen) == self.count:
                # Keep this round visible until the complete replacement is validated.
                self._revision = True
                self._active = None
                break
            index = number - 1
            self._active = None
            if index in self._seen:
                snapshots[index] = ('', 'reset')
            else:
                self._seen[index] = len(self._seen)
                self._active = index, start, end
        tail = text.rfind('[', scan)
        self._scan = tail if tail >= 0 and re.fullmatch(r'[cp]?\d*', text[tail + 1:]) else len(text)
        if pending:
            self._scan = pending[0]
        limit = self._snapshot(pending[1] if pending else len(text), final, snapshots)
        if not self._has_prefix and pending is None and self.count == 1:
            # Unnumbered one-item fallbacks become visible at EOF.
            value = visible_stream_text(text, pending=not final, keep_styles=True)
            issue = stream_output_issue(self.sources[0], value, partial=not final) if self.sources else ''
            if issue:
                snapshots[0] = ('', 'reset')
                limit = StreamOutputLimit('', 0, issue)
            elif final:
                if self.sources:
                    value = value[leading_separator_width(self.sources[0], value):]
                snapshots[0] = (value, 'boundary')
        order = sorted(snapshots, key=lambda index: self._seen.get(index, 0)) if len(snapshots) > 1 else snapshots
        for index in order:
            snapshot = snapshots[index]
            if self.previous.get(index) != snapshot:
                self.emit(TranslationProgress(index, *snapshot))
                self.previous[index] = snapshot
        if limit:
            raise limit

    def reset(self):
        for index in self.previous:
            self.emit(TranslationProgress(index, "", "reset"))
        self._clear()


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
