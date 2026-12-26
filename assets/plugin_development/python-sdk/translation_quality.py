"""Translation validation shared by every provider and storage boundary."""
from dataclasses import dataclass
from collections import Counter
import re
import unicodedata
from .names import translation_body
from .typography import strip_styles


REPEAT_CHAR_LIMIT = 12
LENGTH_RATIO_LIMIT = 3.0
LENGTH_RATIO_MIN_OUTPUT_LENGTH = 100
PLACEHOLDER_PATTERN = re.compile(r"⟦RL_[A-Z]+(?:_\d+)?⟧")
REPEAT_PATTERN = re.compile(r"(.)\1{" + str(REPEAT_CHAR_LIMIT) + r",}", re.S)
_BATCH_RECORD_HEADER = re.compile(r"(?m)^[ \t]*\[([cp]?\d+)\]\[[^\[\]\r\n]*\]")
_MARKDOWN_HEADING = re.compile(r"(?m)^[ \t]*#{1,6}[ \t]+\S")
_MARKDOWN_FENCE = re.compile(r"`{3,}")
_MARKDOWN_SEPARATOR = re.compile(r"(?m)^[ \t]*-{3,}[ \t]*\r?$")
_BOLD_PREFIX = re.compile(r"(?m)^[ \t]*\*\*[ \t]+")
_PROMPT_MARKER = re.compile(
    r"(?<![A-Za-z0-9_])(?:CURRENT_LINES|TARGET_LANGUAGE|Entity[ \t]+Updates|Translation[ \t]+Task)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


def has_merged_batch_records(source, translation):
    """A decoded body may only contain numbered record headers present in its source."""
    headers = _BATCH_RECORD_HEADER.findall(translation)
    return bool(headers and Counter(headers) - Counter(_BATCH_RECORD_HEADER.findall(source)))


def repair_unclosed_brackets(source: str, text: str) -> str:
    """Repair delimiters locally; never infer missing words or token identifiers."""
    if '\n' in text or '\r' in text:
        return text
    tokens = set(PLACEHOLDER_PATTERN.findall(source))
    # Only repair a known source token, with a complete unchanged identifier.
    def token(match):
        expected = match[1] + '⟧'
        return expected if expected in tokens else match[0]
    text = re.sub(r'(⟦RL_[A-Z]+(?:_\d+)?)(?:⟦|(?=$|[\s，。！？、；：,.!?;:]))', token, text)
    pairs = dict(zip('(（「『【《', ')）」』】》'))
    closing = set(pairs.values())
    def pending(value):
        stack = []
        for char in value:
            if char in pairs:
                stack.append(pairs[char])
            elif char in closing:
                if not stack or stack.pop() != char:
                    return None
        return stack
    # An intentionally open source may continue on another dialogue line.
    if pending(clean_text(source)) != []:
        return text
    stack = pending(clean_text(text))
    if stack:
        text = text.rstrip() + ''.join(reversed(stack))
    return text


def clean_text(text: str) -> str:
    """Remove engine display markup, retaining text and protected tokens."""
    value = strip_styles(text)
    for _ in range(3):
        cleaned = re.sub(r"\{[^{}]*\}", "", value)
        if cleaned == value:
            break
        value = cleaned
    return re.sub(
        r"\{/?(?:color|alpha|font|size|b|i|u|s|a|cps|w|p|nw|fast|k|rt|rb|space|vspace)\b[^}\n]*\}?",
        "", value, flags=re.IGNORECASE,
    ).strip()


def collapsed_batch_indices(sources, translations) -> set[int]:
    """Find identical outputs shared by sufficiently different source lines."""
    groups = {}
    for index, (source, translation) in enumerate(zip(sources, translations)):
        value = clean_text(translation).strip().casefold()
        if value:
            groups.setdefault(value, {})[index] = clean_text(source).strip().casefold()

    def substantial(source, chars, words):
        parts = source.split()
        return len(parts) >= words or len(''.join(parts)) >= chars

    collapsed = set()
    for group in groups.values():
        distinct = set(group.values())
        if len(distinct) >= 3:
            if any(substantial(s, 12, 3) for s in distinct):
                collapsed.update(group)
        elif len(distinct) == 2 and all(substantial(s, 18, 4) for s in distinct):
            left, right = (set(s.split()) for s in distinct)
            if len(left & right) / len(left | right) < 0.6:
                collapsed.update(group)
    return collapsed


def translation_structure_issue(source, translation, *, partial=False):
    """Reject new model scaffolding while preserving literal source formatting."""
    pending_line = partial and not translation.rstrip(' \t').endswith(('\n', '\r'))
    source, value = clean_text(source), clean_text(translation)
    markers = lambda text: {re.sub(r'[ \t]+', ' ', match[0]).casefold()
                            for match in _PROMPT_MARKER.finditer(text)}
    if markers(value) - markers(source):
        return 'prompt_leak'
    for pattern in (_MARKDOWN_HEADING, _MARKDOWN_FENCE):
        if pattern.search(value) and not pattern.search(source):
            return 'markdown_leak'
    if len(value.splitlines()) > 1 and not _MARKDOWN_SEPARATOR.search(source):
        for match in _MARKDOWN_SEPARATOR.finditer(value):
            if not pending_line or match.end() < len(value):
                return 'markdown_leak'
    if '**' not in source:
        for match in _BOLD_PREFIX.finditer(value):
            end = value.find('\n', match.end())
            if end < 0:
                if pending_line:
                    continue
                end = len(value)
            if '**' not in value[match.end():end]:
                return 'markdown_leak'
    return ''


@dataclass(frozen=True)
class TranslationQuality:
    text: str
    reasons: tuple[str, ...]
    source_length: int
    translation_length: int
    repeat_char: str = ""

    @property
    def valid(self) -> bool:
        return not self.reasons

    @property
    def reason(self) -> str:
        return "+".join(self.reasons)


def repeated_character(source, value, *, partial=False):
    """Allow bounded source repetitions, including translated vocalizations."""
    matches = REPEAT_PATTERN.finditer(value)
    match = next(matches, None)
    if match is None:
        return ''
    source_runs = Counter((run[1], len(run[0])) for run in REPEAT_PATTERN.finditer(source))
    while match is not None:
        char, size = match[1], len(match[0])
        candidates = []
        for (original, length), available in source_runs.items():
            if not available or not (original == char or (original.isalpha() and char.isalpha())):
                continue
            # Letter runs may change language; other runs keep their character.
            # Decorations retain their exact length except while still streaming.
            if length == size or (length > size and
                    (char.isalnum() or partial and match.end() == len(value))):
                candidates.append((original, length))
        if not candidates:
            return char
        # Consume the smallest sufficient run, leaving longer source runs available.
        source_runs[min(candidates, key=lambda run: run[1])] -= 1
        match = next(matches, None)
    return ''


def exceeds_translation_length(source, value):
    if not source or len(value) <= LENGTH_RATIO_MIN_OUTPUT_LENGTH:
        return False
    # Count full-width source characters as two units.
    source_units = sum(2 if unicodedata.east_asian_width(char) in ('W','F') else 1 for char in source)
    return len(value) > int(source_units * LENGTH_RATIO_LIMIT)


def stream_output_issue(source, translation, *, partial=True):
    """Check limits that can already be evaluated on unfinished text."""
    if issue := translation_structure_issue(source, translation, partial=partial):
        return issue
    source, value = clean_text(source), clean_text(translation)
    if has_merged_batch_records(source, value):
        return 'merged_batch_records'
    if repeated_character(source, value, partial=partial):
        return 'repeat_char'
    if exceeds_translation_length(source, value):
        return 'length_ratio'
    return ''


def validate_translation(source: str, translation: str) -> TranslationQuality:
    translation = translation_body(translation, source=source)
    translation = repair_unclosed_brackets(source, translation)
    source_clean, value = clean_text(source), clean_text(translation)
    reasons = []
    if not value:
        reasons.append("empty")
    if issue := translation_structure_issue(source, translation):
        reasons.append(issue)
    if has_merged_batch_records(source_clean, value):
        reasons.append("merged_batch_records")
    if sorted(PLACEHOLDER_PATTERN.findall(strip_styles(source))) != sorted(PLACEHOLDER_PATTERN.findall(strip_styles(translation))):
        reasons.append("placeholder_mismatch")
    if len(source_clean.splitlines()) > 1 and re.fullmatch(r"[^\r\n:：]+[:：]\s*", value):
        reasons.append("label_only")
    repeated = repeated_character(source_clean, value)
    if repeated:
        reasons.append("repeat_char")
    if exceeds_translation_length(source_clean, value):
        reasons.append("length_ratio")
    return TranslationQuality(value, tuple(reasons), len(source_clean), len(value), repeated)
