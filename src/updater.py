# -*- coding: utf-8 -*-
"""GitHub release checks for manual updates."""

from __future__ import annotations

from packaging.version import InvalidVersion, Version
from dataclasses import dataclass

import httpx


GITHUB_API_BASE = "https://api.github.com"


@dataclass
class ReleaseInfo:
    tag_name: str
    html_url: str
    body: str
    published_at: str


def is_newer_version(latest: str, current: str) -> bool:
    try:
        return Version(latest) > Version(current)
    except InvalidVersion:
        return False


def fetch_latest_release(repo: str, timeout_sec: float = 8.0) -> tuple[ReleaseInfo | None, str | None]:
    repo = str(repo or "").strip().strip("/")
    if not repo or "/" not in repo:
        return None, "Invalid GitHub repo. Expected format: owner/repo"

    url = f"{GITHUB_API_BASE}/repos/{repo}/releases/latest"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "RenpyLens-Updater",
    }

    try:
        with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except httpx.TimeoutException:
        return None, "TIMEOUT: Failed to fetch latest release from GitHub"
    except httpx.NetworkError as e:
        return None, f"NETWORK: Failed to fetch latest release from GitHub: {e}"
    except Exception as e:
        return None, f"Failed to fetch latest release: {e}"

    tag_name = str(data.get("tag_name", "") or "")
    html_url = str(data.get("html_url", "") or "")
    body = str(data.get("body", "") or "")
    published_at = str(data.get("published_at", "") or "")

    if not tag_name:
        return None, "Latest release does not contain tag_name"
    if not html_url:
        return None, "Latest release does not contain html_url"

    return ReleaseInfo(
        tag_name=tag_name,
        html_url=html_url,
        body=body,
        published_at=published_at,
    ), None
