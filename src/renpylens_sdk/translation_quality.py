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
    matches = REPEAT_PATTERN.finditer(value)
    match = next(matches, None)
    if match is None:
        return ''
    decorations = Counter((run[1], len(run[0])) for run in REPEAT_PATTERN.finditer(source)
                          if run[1].isspace() or unicodedata.category(run[1])[0] in ('P', 'S'))
    while match is not None:
        char, size = match[1], len(match[0])
        if decorations[char, size]:
            decorations[char, size] -= 1
        elif not (partial and match.end() == len(value) and
                  any(available and symbol == char and length > size
                      for (symbol, length), available in decorations.items())):
            return char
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
    source, value = clean_text(source), clean_text(translation)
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
