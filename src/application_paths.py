"""Platform defaults shared by storage and desktop presentation."""

import sys
from pathlib import Path


def resource_path(*parts: str) -> Path:
    root = Path(sys._MEIPASS) if getattr(sys,'frozen',False) else Path(__file__).resolve().parents[1]
    return root.joinpath(*parts)


def application_data_dir() -> str:
    from profile_migration import prepare_profile
    return str(prepare_profile())


def session_path() -> Path:
    return Path(application_data_dir()) / 'desktop-session.json'


DEFAULT_FONT_FAMILY = "PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei"
