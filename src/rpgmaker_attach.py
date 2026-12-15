"""Load the ordinary MV/MZ bridge inside an already running NW.js renderer."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import time

import psutil

from i18n import resource_path, tr
from process_runtime import RunningGameProcess


def game_processes(executable, *, pid=None):
    expected = os.path.normcase(os.path.abspath(executable))
    matches = [process for process in psutil.process_iter(["exe", "cmdline", "ppid"])
               if process.info["exe"] and os.path.normcase(os.path.abspath(process.info["exe"])) == expected]
    renderers = [process for process in matches if "--type=renderer" in (process.info["cmdline"] or [])]
    browsers = [process for process in matches if not any(arg.startswith("--type=") for arg in process.info["cmdline"] or [])]
    if pid is not None:
        from process_runtime import process_ancestry
        selected = process_ancestry(pid)
        browsers = [process for process in browsers if process.pid in selected]
        if not browsers:
            return []
        browser = browsers[0].pid
        renderers = [process for process in renderers if browser in process_ancestry(process.pid)]
    if len(browsers) > 1:
        raise ValueError(str(tr("dialog.renpy_attach_process", count=len(browsers))))
    return renderers or browsers


def attach_scripts(target, parameters, request_path, result_path):
    # App.startPath identifies the package even when a shortcut changes cwd.
    probe = """(function() {
        if (typeof window === 'undefined' || typeof require !== 'function' ||
            typeof Utils === 'undefined' || typeof Game_Interpreter !== 'function' ||
            typeof Window_Message !== 'function' || typeof Window_ChoiceList !== 'function') return false;
        try {
            var app = typeof nw !== 'undefined' ? nw.App : require('nw.gui').App;
            var normalize = function(value) { return require('fs').realpathSync(value).replace(/\\\\/g, '/').toLowerCase(); };
            var start = app.startPath || require('path').dirname(require('process').mainModule.filename);
            return (normalize(start) === normalize(ROOT_PATH) || normalize(start) === normalize(CONTENT_PATH)) && Utils.RPGMAKER_NAME === ENGINE_NAME;
        } catch (error) { return false; }
    })()""".replace("ROOT_PATH", json.dumps(target.root_dir)).replace("CONTENT_PATH", json.dumps(target.content_dir)).replace("ENGINE_NAME", json.dumps("MZ" if target.engine == "rpgmaker_mz" else "MV"))
    source = """(function() {
        var fs = require('fs'), request = REQUEST_PATH, result = RESULT_PATH;
        if (!fs.existsSync(request)) return true;
        function finish(value) {
            try {
                if (!fs.existsSync(request)) return;
                fs.writeFileSync(result + '.tmp', JSON.stringify(value));
                fs.renameSync(result + '.tmp', result);
            } catch (error) {}
        }
        try {
            if (!window.__renpyLensBridge && (PluginManager._scripts || []).some(function(name) {
                return String(name).toLowerCase() === 'renpylensbridge';
            })) {
                finish({ok:false, code:'LEGACY_BRIDGE'});
                return true;
            }
            window.__renpyLensAttachParameters = PARAMETERS;
            (0, eval)(BRIDGE_SOURCE);
            window.__renpyLensBridge.ready(finish);
        } catch (error) {
            delete window.__renpyLensAttachParameters;
            finish({ok:false, error:String(error.stack || error)});
        }
        return true;
    })()"""
    for key, value in {"REQUEST_PATH": str(request_path), "RESULT_PATH": str(result_path),
                       "PARAMETERS": parameters, "BRIDGE_SOURCE": resource_path("assets", "RenpyLensBridge.js").read_text(encoding="utf-8")}.items():
        source = source.replace(key, json.dumps(value, ensure_ascii=True))
    return probe, source


def attach_running_game(target, parameters, *, timeout=10.0, pid=None, guest_sources=()):
    from injector import _deployment_generation
    from renpylens_sdk.native_guests import DIRECTORY, _game_transaction, _plan_guests
    deployed = (f'{DIRECTORY}/index.json', 'js/plugins.js', 'js/plugins/RenpyLensBridge.js')
    with _game_transaction(target.content_dir, 'attach RPG Maker') as transaction:
        processes = game_processes(target.exe_path, pid=pid)
        if not processes:
            raise ProcessLookupError(str(tr("status.game_exited")))
        _plan_guests(transaction, guest_sources, target.content_dir, 'nwjs-guest')
        transaction.commit()
        generation = _deployment_generation(transaction, deployed)
    process = _attach_renderers(target, dict(parameters, nativeRoot=str(target.content_dir)), processes, timeout)
    with _game_transaction(target.content_dir, 'confirm RPG Maker attachment') as transaction:
        if _deployment_generation(transaction, deployed) != generation:
            raise RuntimeError('RPG Maker deployment changed during attachment')
    return process


def _attach_renderers(target, parameters, processes, timeout):
    import frida
    device = frida.get_local_device()
    deadline = time.monotonic() + timeout
    for index, process in enumerate(processes):
        with tempfile.TemporaryDirectory(prefix="renpylens-nw-attach-") as directory:
            request, result = Path(directory) / "request", Path(directory) / "result.json"
            request.touch()
            probe, source = attach_scripts(target, parameters, request, result)
            session = device.attach(process.pid)
            try:
                script = session.create_script(resource_path("assets", "NwjsAttach.js").read_text(encoding="utf-8"))
                script.load()
                script.exports_sync.start(probe, source)
                renderer_deadline = time.monotonic() + max(.5, (deadline - time.monotonic()) / (len(processes) - index))
                while not result.exists():
                    status = script.exports_sync.status()
                    if status["error"]:
                        raise RuntimeError(status["error"])
                    if not process.is_running():
                        raise ProcessLookupError(str(tr("status.game_exited")))
                    if time.monotonic() >= renderer_deadline:
                        break
                    time.sleep(.05)
                if result.exists():
                    response = json.loads(result.read_text(encoding="utf-8"))
                    if not response["ok"]:
                        if response.get("code") == "LEGACY_BRIDGE":
                            raise RuntimeError(str(tr("dialog.runtime_attach_legacy")))
                        from core import logging as journal
                        journal.emit("game", "hook.attach_detail", response["error"], level="DEBUG", body=True)
                        raise RuntimeError(str(tr("dialog.runtime_attach_failed", engine=target.engine_label)))
                    expected = os.path.normcase(os.path.abspath(target.exe_path))
                    owner = next((parent for parent in process.parents()
                                  if os.path.normcase(parent.exe()) == expected and not any(
                                      arg.startswith("--type=") for arg in parent.cmdline())), process)
                    return RunningGameProcess(owner)
            finally:
                request.unlink(missing_ok=True)
                try:
                    session.detach()
                except frida.InvalidOperationError:
                    pass
    raise TimeoutError(str(tr("dialog.runtime_attach_timeout", engine=target.engine_label)))
