"""Hot-load the existing Ren'Py hook at an engine main-thread boundary.

Frida is used only to enqueue a CPython pending call. Text and control continue
through the existing socket protocol; no instrumentation process stays resident.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import textwrap
import time

import psutil

from engine_adapters import renpy_hook_directory
from i18n import resource_path, tr
from injector import _deployment_generation, _render_hook_script, _hook_source_fingerprint, running_game_pids
from process_runtime import RunningGameProcess
from renpylens_sdk.native_guests import DIRECTORY, _game_transaction
from renpylens_semantics.native_prediction import semantics_source_sha256


def installer_source(request_path: Path, result_path: Path) -> str:
    # This source runs in Ren'Py 7's Python 2 as well as Ren'Py 8's Python 3.
    return textwrap.dedent('''\
        import json
        import os
        import sys
        import traceback

        request_path = REQUEST_PATH
        result_path = RESULT_PATH

        def finish(result):
            try:
                with open(result_path + ".tmp", "w") as stream:
                    json.dump(result, stream)
                os.rename(result_path + ".tmp", result_path)
            except IOError:
                pass

        def install():
            # Removing the request cancels installation queued for a later
            # interaction. It must not hook an old game after the host timed out.
            if not os.path.isfile(request_path):
                return
            try:
                with open(request_path, "rb") as stream:
                    request = json.loads(stream.read().decode("utf-8"))
                renpy = sys.modules.get("renpy")
                if renpy is None:
                    raise RuntimeError("Ren'Py is not initialized")
                normalize = lambda path: os.path.normcase(os.path.realpath(path))
                if normalize(renpy.config.gamedir) != normalize(request["content_dir"]):
                    raise RuntimeError("The running game does not match the selected game directory")
                runtime = sys.modules.get("_renpylens_hook")
                if runtime is None:
                    renpy._renpylens_kernel_path = request["kernel_path"]
                    if request["kernel_path"] not in sys.path:
                        sys.path.insert(0, request["kernel_path"])
                    exec(compile(request["bootstrap"], "<RenpyLens hook>", "exec"), {})
                    runtime = sys.modules["_renpylens_hook"]
                reconnect = getattr(runtime, "_translator_reconnect", None)
                if not hasattr(runtime, "_translator_prediction_status"):
                    raise RuntimeError("The loaded Hook predates native capabilities; restart the game")
                if getattr(runtime, "_translator_hook_sha256", None) != request["hook_sha256"]:
                    raise RuntimeError("The loaded Hook has changed; restart the game to update its callbacks")
                if getattr(runtime, "_translator_semantics_sha256", None) != request["semantics_sha256"]:
                    raise RuntimeError("The loaded Semantic Kernel has changed; restart the game")
                renpy._renpylens_kernel_path = request["kernel_path"]
                if reconnect is not None:
                    reconnect(request["port"])
                    if not runtime._translator_control_ready.wait(2) or runtime._translator_control_error:
                        raise RuntimeError(runtime._translator_control_error or "Hook control socket did not start")
                else:
                    # Hooks installed by an earlier desktop keep their callback
                    # objects and control listener. Reconnect without reloading
                    # their module or registering a second set of callbacks.
                    if runtime._translator_control_port != request["port"] + 1:
                        raise RuntimeError("The loaded legacy Hook uses a different control port; restart the game")
                    import socket
                    peer = socket.create_connection(("127.0.0.1", runtime._translator_control_port), timeout=1)
                    peer.close()
                    runtime._translator_port = request["port"]
                    runtime._translator_last_visible_signature = None
                    runtime._translator_last_menu_signature = None
                    runtime._translator_runtime_ready_sent = False
                    runtime._translator_send_type("hook_ready", control_port=runtime._translator_control_port,
                                                  session_id=runtime._translator_session_id, branch_prefetch=True)
                if runtime._translator_callback not in renpy.config.all_character_callbacks:
                    raise RuntimeError("Ren'Py dialogue callback was not installed")
                runtime._translator_interact_callback()
                finish({"ok": True})
            except BaseException:
                finish({"ok": False, "error": traceback.format_exc()})

        try:
            if os.path.isfile(request_path):
                renpy = sys.modules.get("renpy")
                invoke = getattr(renpy, "invoke_in_main_thread", None)
                if invoke is None:
                    invoke = getattr(getattr(renpy, "exports", None), "invoke_in_main_thread", None)
                if invoke is not None:
                    invoke(install)
                else:
                    interface = getattr(getattr(renpy, "display", None), "interface", None)
                    interface.invoke_queue.append((install, (), {}))
        except BaseException:
            finish({"ok": False, "error": traceback.format_exc()})
    ''').replace("REQUEST_PATH", "u" + ascii(str(request_path))).replace("RESULT_PATH", "u" + ascii(str(result_path)))


def attach_running_game(target, port: int, *, timeout: float = 10.0, pid=None):
    import frida
    from process_runtime import process_ancestry

    pids = running_game_pids(target.exe_path)
    if pid is not None:
        pids = [candidate for candidate in pids if pid in process_ancestry(candidate)]
    if not pids:
        raise ProcessLookupError(str(tr("status.game_exited")))
    if len(pids) > 1:
        raise ValueError(str(tr("dialog.renpy_attach_process", count=len(pids))))
    process = psutil.Process(pids[0])
    rendered = _render_hook_script(str(resource_path("assets", "_translator_hook.rpy")), port)
    bootstrap = textwrap.dedent(rendered.split("init python hide:\n", 1)[1])
    installation = Path(renpy_hook_directory(target))
    kernel = installation / "_renpylens_semantics.zip"
    deployed = (".renpylens-hook.json", "_translator_hook.rpy", kernel.name, f"{DIRECTORY}/index.json")
    with _game_transaction(installation, 'read RenPy attachment deployment') as transaction:
        generation = _deployment_generation(transaction, deployed)
        semantics = semantics_source_sha256(str(kernel))
    with tempfile.TemporaryDirectory(prefix="renpylens-attach-") as directory:
        folder = Path(directory)
        request_path, result_path = folder / "request.json", folder / "result.json"
        request_path.write_text(json.dumps({"content_dir": target.content_dir, "port": port,
            "hook_sha256": _hook_source_fingerprint(resource_path("assets", "_translator_hook.rpy").read_text(encoding="utf-8")),
            "semantics_sha256": semantics,
            "kernel_path": str(kernel),
            "bootstrap": bootstrap}, ensure_ascii=True), encoding="utf-8")
        session = frida.get_local_device().attach(process.pid)
        try:
            script = session.create_script(resource_path("assets", "RenpyAttach.js").read_text(encoding="utf-8"))
            script.load()
            script.exports_sync.schedule(installer_source(request_path, result_path))
            deadline = time.monotonic() + timeout
            while not result_path.exists():
                if not process.is_running():
                    raise ProcessLookupError(str(tr("status.game_exited")))
                if time.monotonic() >= deadline:
                    raise TimeoutError(str(tr("dialog.renpy_attach_timeout")))
                time.sleep(.025)
            result = json.loads(result_path.read_text(encoding="utf-8"))
            if not result["ok"]:
                from core import logging as journal
                journal.emit("game", "hook.attach_detail", result["error"], level="DEBUG", body=True)
                raise RuntimeError(str(tr("dialog.renpy_attach_failed")))
            with _game_transaction(installation, 'confirm RenPy attachment') as transaction:
                if _deployment_generation(transaction, deployed) != generation:
                    raise RuntimeError('RenPy deployment changed during attachment')
        finally:
            request_path.unlink(missing_ok=True)
            try:
                session.detach()
            except frida.InvalidOperationError:
                pass  # The game may have exited while the attach was pending.
    return RunningGameProcess(process)
