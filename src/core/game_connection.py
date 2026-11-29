"""Resolve the game behind a selected runtime process."""
from pathlib import Path

import psutil

from engine_adapters import detect_game, ENGINE_RENPY
from i18n import tr


def game_target_for_process(pid):
    try:
        process = psutil.Process(pid)
        executable = Path(process.exe())
        target = detect_game(str(executable))
        if target:
            return target
        # Ren'Py interpreters and macOS helper processes can live beneath
        # the launcher. Only consider parents from the same installation.
        for parent in process.parents():
            try:
                launcher = Path(parent.exe())
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
            if executable.is_relative_to(launcher.parent):
                target = detect_game(str(launcher))
                if target:
                    return target
        # A Ren'Py launcher may already have exited, leaving its lib runtime.
        for folder in executable.parents:
            if folder.name != 'lib':
                continue
            root = folder.parent
            candidates = [root / executable.name, root / (executable.stem + '.sh')]
            for path in candidates:
                target = detect_game(str(path))
                if target and target.engine == ENGINE_RENPY:
                    return target
            candidates = [target for path in (*root.glob('*.exe'), *root.glob('*.sh'))
                          if (target := detect_game(str(path))) and target.engine == ENGINE_RENPY]
            if len(candidates) == 1:
                return candidates[0]
            break
    except psutil.NoSuchProcess as error:
        raise ProcessLookupError(str(tr('status.game_exited'))) from error
    except psutil.AccessDenied as error:
        raise PermissionError(str(tr('dialog.window_pick_access_denied'))) from error
    raise ValueError(str(tr('dialog.unsupported_game')))
