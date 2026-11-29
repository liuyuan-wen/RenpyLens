"""Game process and bridge state owned by the game session service."""
from dataclasses import dataclass, replace
from typing import Any

@dataclass
class GameState:
    target: Any = None
    executable: str | None = None
    launch: Any = None
    process: Any = None
    installed: bool = False
    config_dirty: bool = False
    session_id: str = ''
    graph_id: str = ''
    running: bool = False
    bridge: Any = None
    restored_running: bool = False
    server: Any = None

    def snapshot(self):
        return replace(self)
