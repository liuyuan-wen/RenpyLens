"""The batch request and result contract used throughout the host."""
from dataclasses import dataclass, field, replace
from copy import deepcopy
from typing import Sequence
from .typography import normalize_typography
import uuid


def current_lines(content: str) -> str:
    """Read the translation body in structured requests and older captures."""
    if content.startswith('GAME_TITLE:'):
        return content.partition('\nCURRENT_LINES:\n')[2]
    if content.startswith(('Previous dialogue:\n', 'Current lines:\n')):
        return content.rsplit('Current lines:\n', 1)[-1]
    return content


@dataclass(frozen=True)
class TranslationProgress:
    """Stream preview or an independently validated result from prefetch."""
    index: int
    text: str
    state: str = 'partial'
    style_spans: list[dict] = field(default_factory=list)
    speaker_translation: str = ''


@dataclass(frozen=True)
class TranslationEntry:
    source: str
    character: dict = field(default_factory=dict)
    id: str = ''
    typography: dict = field(default_factory=dict)
    token_values: dict = field(default_factory=dict)


@dataclass(frozen=True)
class TranslationHistoryEntry:
    source: str
    translation: str = ''
    character: dict = field(default_factory=dict)


@dataclass(frozen=True)
class NameUpdate:
    """A proper-name update; omitted entity_type retains the legacy person contract."""
    index: int
    kind: str
    source: str
    translation: str | None = None
    note: str | None = None
    history_index: int | None = None
    entity_type: str | None = None
    gender: str | None = None
    note_mode: str = 'replace'
    aliases: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class BatchRequest:
    entries: Sequence[TranslationEntry]
    source_lang: str | None = None
    target_lang: str | None = None
    game_title: str = "Unknown Game"
    history: Sequence[TranslationHistoryEntry] = ()
    extract_names: bool = False
    # Personal names only. Other proper names always collect translations.
    collect_name_translations: bool = True
    histories: Sequence[Sequence[TranslationHistoryEntry]] | None = None
    entity_protocol: str = 'legacy'

    def __post_init__(self):
        from .translation_quality import PLACEHOLDER_PATTERN
        object.__setattr__(self, 'entries', tuple(
            replace(entry, id=entry.id or uuid.uuid4().hex, character=deepcopy(entry.character),
                    typography=normalize_typography(entry.source,entry.typography),
                    token_values={token:deepcopy(value) for token,value in entry.token_values.items()
                                  if token in PLACEHOLDER_PATTERN.findall(entry.source)}) for entry in self.entries))
        object.__setattr__(self,'history',tuple(deepcopy(self.history)))
        if self.histories is not None:
            object.__setattr__(self,'histories',tuple(tuple(deepcopy(rows)) for rows in self.histories))

    @classmethod
    def from_texts(cls, texts, source_lang=None, target_lang=None,
                   game_title="Unknown Game", characters=None, history=(), extract_names=False,
                   collect_name_translations=True, ids=None, histories=None, typographies=None, token_values=None,
                   entity_protocol='legacy'):
        profiles = list(characters) if characters is not None else [{} for _ in texts]
        if len(profiles) != len(texts):
            raise ValueError("Character metadata must match the batch length")
        identities = list(ids) if ids is not None else [uuid.uuid4().hex for _ in texts]
        if len(identities) != len(texts) or (histories is not None and len(histories) != len(texts)):
            raise ValueError('Entry identities and histories must match the batch length')
        styles = list(typographies) if typographies is not None else [{} for _ in texts]
        if len(styles) != len(texts):
            raise ValueError('Typography must match the batch length')
        values = list(token_values) if token_values is not None else [{} for _ in texts]
        if len(values) != len(texts):
            raise ValueError("Token values must match the batch length")
        return cls(tuple(TranslationEntry(text, profile, identity, style, value) for text, profile, identity, style, value in zip(texts, profiles, identities, styles, values)),
                   source_lang, target_lang, game_title, tuple(history), extract_names, collect_name_translations,
                   tuple(tuple(value) for value in histories) if histories is not None else None, entity_protocol)


@dataclass
class BatchResult:
    translations: list[str]
    failures: dict[int, str] = field(default_factory=dict)
    pending: set[int] = field(default_factory=set)
    error: Exception | None = None
    name_updates: list[NameUpdate] = field(default_factory=list)
    style_spans: dict[int, list[dict]] = field(default_factory=dict)
    speaker_translations: dict[int, str] = field(default_factory=dict)

    def require_values(self) -> list[str]:
        """Read a completed response at a boundary that reports request errors."""
        if self.error is not None:
            raise self.error
        return self.translations
