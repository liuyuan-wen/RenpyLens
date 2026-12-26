"""Desktop editor presence, scoped to the owning RPC connection."""
import threading
from contextlib import contextmanager
from typing import NamedTuple

from renpylens_sdk.contracts import ServiceError

__all__ = ["DraftConflictError", "WorkbenchDraftRegistry"]


class DraftConflictError(ServiceError):
    entry_ids: tuple[str, ...]

    def __init__(self, entry_ids):
        self.entry_ids = tuple(entry_ids)
        super().__init__("DRAFT_CONFLICT", "Workbench entries are being edited.",
                         {"entry_ids": list(self.entry_ids)})


class _State(NamedTuple):
    game_id: str
    target_lang: str
    entry_id: str
    expected_version: str
    revision: int
    dirty: bool
    editing: bool


class WorkbenchDraftRegistry:
    def __init__(self):
        self._lock = threading.RLock()
        self._entries: dict[tuple[str, str], _State] = {}
        # A late packet must not resurrect a cleared editor before disconnect.
        self._revisions: dict[tuple[str, str], int] = {}

    def update_state(self, connection_owner, *, editor_id, game_id, target_lang,
                     entry_id, expected_version, revision, dirty, editing=False) -> dict:
        key = connection_owner, editor_id
        with self._lock:
            previous = self._revisions.get(key)
            if previous is not None and revision <= previous:
                return {"accepted": False, "revision": previous}
            self._revisions[key] = revision
            if dirty or editing:
                self._entries[key] = _State(game_id, target_lang, entry_id, expected_version,
                                            revision, bool(dirty), bool(editing))
            else:
                self._entries.pop(key, None)
            return {"accepted": True, "revision": revision,
                    "dirty": bool(dirty), "editing": bool(editing)}

    def clear_connection(self, connection_owner) -> int:
        with self._lock:
            removed = 0
            for key in list(self._revisions):
                if key[0] == connection_owner:
                    del self._revisions[key]
                    removed += self._entries.pop(key, None) is not None
            return removed

    def clear_editor(self, connection_owner, editor_id) -> bool:
        with self._lock:
            return self._entries.pop((connection_owner, editor_id), None) is not None

    def conflicts(self, game_id, target_lang, entry_ids) -> list[str]:
        ids = set(entry_ids)
        with self._lock:
            return sorted({row.entry_id for row in self._entries.values()
                           if row.game_id == game_id and row.target_lang == target_lang
                           and row.entry_id in ids})

    @contextmanager
    def reserve_commit(self, game_id, target_lang, entry_ids):
        """Hold through the local DB commit only. Never perform network I/O here."""
        with self._lock:
            conflicting = self.conflicts(game_id, target_lang, entry_ids)
            if conflicting:
                raise DraftConflictError(conflicting)
            yield
