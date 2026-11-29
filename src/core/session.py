"""Transient session handoff, using the existing profile and game identity."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import tempfile
from application_paths import application_data_dir
from injector import GameLaunchSpec
from engine_adapters import engine_adapter


def session_path():
    return Path(application_data_dir()) / 'desktop-session.json'


def prepare(core, view):
    if core.overlay.process:
        core.overlay.process.flush()
    target = core.session.state.target
    state = {'game_path':(target.bundle_path or target.exe_path) if target else '',
             'session_id':core.session.state.session_id,'graph_id':core.session.state.graph_id,
             'installed':core.session.state.installed,'ready':core.translation.hook_session_ready,
             'prefetch_control':core.translation.hook_prefetch_control,
             'hook_session_id':core.translation.hook_control_session,
             'runtime_ready':core.translation.hook_runtime_ready,'display':core.translation.last_displayed_data,
             'workbench_game':core.workbench.scope()['game_id'],'view':view,
             'running':core.session.state.running,
             'launch':asdict(core.session.state.launch) if core.session.state.launch else None}
    path = session_path();path.parent.mkdir(parents=True,exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(state,stream,ensure_ascii=False);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return core.close(preserve_hook=True)


def restore(core):
    path = session_path()
    if not path.exists():
        return None
    state = json.loads(path.read_text(encoding='utf-8'))
    if state.get('game_path'):
        core.session.select_game(state['game_path'])
        core.session.state.session_id,core.session.state.graph_id = state['session_id'],state['graph_id']
        core.session.state.installed = state['installed']
        adapter = core.session.engine_adapter(core.session.state.target.engine)
        core.translation.hook_prefetch_control = state.get('prefetch_control', False) and not adapter.attach_requires_restart
        core.translation.hook_control_session = state.get('hook_session_id','') if not adapter.attach_requires_restart else ''
        core.session.server.protocol.set_expected_session(core.session.state.session_id if adapter.session_identity else '')
        restart_required = adapter.attach_requires_restart
        if state['ready'] and not restart_required:
            core.translation.hook_session_ready = True;core.translation.hook_ready_event.set()
        if state['runtime_ready'] and not restart_required:
            core.translation.mark_hook_runtime_ready()
        if state.get('launch'):
            core.session.state.launch = GameLaunchSpec(**state['launch'])
        if not restart_required:
            core.translation.last_displayed_data = state['display']
        core.session.state.running = state.get('running',False)
        core.session.state.restored_running = core.session.state.running
        if core.session.state.restored_running:
            core.session.track_playtime()
        if restart_required and core.session.state.restored_running:
            from i18n import tr
            core.publish('error', {'code': 'RGSS3_RESTART_REQUIRED', 'message': str(tr('dialog.rgss3_restart_required'))})
        if adapter.bridge_factory and not restart_required and core.session.state.restored_running:
            # Native instrumentation belongs to the old Python host. Restore a
            # fresh event graph before accepting text from the running process.
            core.session.start_bridge(attach=True)
    core.workbench.select_scope(state.get('workbench_game',''))
    path.unlink()
    return state.get('view')
