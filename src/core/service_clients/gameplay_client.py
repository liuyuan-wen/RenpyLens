"""JSON ports for session state and live translation; no process objects cross RPC."""
from dataclasses import asdict
import time

from engine_adapters import GameTarget, EngineCapabilities
from injector import GameLaunchSpec
from request_policy import AdmissionState
from renpylens_sdk.contracts import ServiceError
from .engine_client import EngineClient
from core.game_state import GameState


def target(value):
    return GameTarget(**{**value,'capabilities':EngineCapabilities(**value['capabilities'])}) if value else None


class SessionState:
    fields = {'target','executable','launch','installed','config_dirty','session_id','graph_id','running','restored_running'}
    def __init__(self, service):
        object.__setattr__(self,'service',service)
        object.__setattr__(self,'local',None)

    def bind_local(self, state):
        object.__setattr__(self,'local',state)
    def __getattr__(self, name):
        if name not in self.fields | {'process','bridge'}: raise AttributeError(name)
        if self.local is not None and name in self.fields:
            return getattr(self.local, name)
        return getattr(self.snapshot(),name)

    def snapshot(self):
        values = self.service.call('snapshot', {})
        values['target'] = target(values['target'])
        if values['launch']: values['launch'] = GameLaunchSpec(**values['launch'])
        for name in ('process','bridge'):
            if values[name]: values[name] = ProcessState(values[name])
        return GameState(**values)
    def __setattr__(self, name, value):
        if name not in self.fields: raise AttributeError(name)
        if name in ('target','launch') and value is not None: value = asdict(value)
        self.service.call('patch', {'fields':{name:value}})


class ProcessState:
    def __init__(self, snapshot): self.snapshot = snapshot
    @property
    def pid(self): return self.snapshot['pid']
    @property
    def connected(self): return self.snapshot['connected']
    def poll(self): return self.snapshot['exit_code']


class SessionClient:
    def __init__(self, context):
        self.service = context.require('session')
        self.state = SessionState(self.service)
        self.engines = EngineClient(context)
        self.engine_adapter = self.engines.adapter
        self.server = self
        self.protocol = self
    def select_game(self, path): return self.service.call('games.select', {'path':path})
    def start_game(self): return self.service.call('games.start', {})
    def disconnect_game(self, *, keep_selected=False): return self.service.call('games.disconnect', {'keep_selected':keep_selected})
    def pick_window(self): return self.service.call('games.pick_window', {})
    def cancel_window_pick(self): return self.service.call('games.cancel_window_pick', {})
    def attach_process(self, pid): return self.service.call('games.attach', {'pid':pid})
    def install_bridge(self): return self.service.call('games.install_bridge', {})
    def uninstall_bridge(self): return self.service.call('games.uninstall_bridge', {})
    def restart_server(self, port): return self.service.call('restart_server', {'port':port})
    def close_bridge(self): return self.service.call('close_bridge', {})
    def start_bridge(self, *, attach=False, pid=None): return self.service.call('start_bridge', {'attach':attach,'pid':pid})
    def track_playtime(self): return self.service.call('track_playtime', {})
    def set_expected_session(self, session_id): return self.service.call('expected_session', {'session_id':session_id})
    def configure_prefetch(self): return self.service.call('prefetch', {'operation':'configure'})
    def sync_prefetch(self): return self.service.call('prefetch', {'operation':'sync'})
    def send_control(self, command, payload): return self.service.call('control', {'command':command,'payload':payload})
    def is_running(self, executable): return self.service.call('is_running', {'executable':executable})
    def check_uninstall_target(self, game): return self.service.call('check_uninstall_target', {'target':asdict(game)})
    def check_uninstall_targets(self, games):
        try:
            return self.service.call('check_uninstall_targets', {'targets':[asdict(game) for game in games]})
        except ServiceError as error:
            if error.code != 'UNKNOWN_METHOD':
                raise
            # Existing third-party session providers retain their single-target guard.
            for game in games:
                self.check_uninstall_target(game)
    def uninstall_target(self, game): return tuple(self.service.call('uninstall_target', {'target':asdict(game)}))
    def close(self, **_): pass  # The selected provider's deactivate owns its lifetime.


class RemoteFlag:
    def __init__(self, inspect, name): self.inspect, self.name = inspect, name
    def is_set(self): return bool(self.inspect()[self.name])
    def wait(self, seconds):
        deadline = time.monotonic()+seconds
        while not self.is_set():
            if time.monotonic() >= deadline: return False
            time.sleep(min(.05,max(0,deadline-time.monotonic())))
        return True
    def set(self): self.inspect({'fields':{self.name:True}})


class LiveClient:
    fields = {'last_displayed_data','formatted_overlay_runs','screen_text_active','text_generation',
              'hook_session_ready','hook_runtime_ready','hook_prefetch_control','hook_control_session','foreground_pending','current_entry_id'}
    def __init__(self, context):
        object.__setattr__(self,'service',context.require('translation.live'))
        object.__setattr__(self,'batch_service',context.require('translation.batch'))
        object.__setattr__(self,'admission',AdmissionState())
        object.__setattr__(self,'foreground_translation_pending',RemoteFlag(self.inspect,'foreground_pending'))
        object.__setattr__(self,'hook_ready_event',RemoteFlag(self.inspect,'hook_session_ready'))
        object.__setattr__(self,'hook_runtime_ready_event',RemoteFlag(self.inspect,'hook_runtime_ready'))
    def inspect(self, patch=None):
        return self.service.call('patch',patch) if patch else self.service.call('snapshot',{})
    def __getattr__(self, name):
        if name in self.fields: return self.inspect()[name]
        raise AttributeError(name)
    def __setattr__(self, name, value):
        if name not in self.fields: raise AttributeError(name)
        self.service.call('patch', {'fields':{name:value}})
    def reset_hook_session_state(self): return self.service.call('reset', {'runtime':False})
    def reset_runtime_text(self): return self.service.call('reset', {'runtime':True})
    def configure_flash_prefetch(self): return self.service.call('configure_prefetch',{})
    def sync_prefetch_settings(self): return self.service.call('sync_prefetch',{})
    def send_hook_control_command(self, command, payload=None): return tuple(self.service.call('control', {'command':command,'payload':payload or {}}))
    def reset_branch_prefetch(self, discard_results=False, rebuild_translator=False, reset_event_order=True):
        return self.service.call('reset_prefetch',{'discard_results':discard_results,'rebuild_translator':rebuild_translator,'reset_event_order':reset_event_order})
    def rebuild_translator(self): return self.service.call('rebuild',{})
    def on_text_received(self, *args): return self.service.call('text',{'args':list(args)})
    def on_text_event_received(self, event): return self.service.call('text_event',{'event':event})
    def on_fast_current_received(self, event): return self.service.call('fast_current',{'event':event})
    def on_prefetch_received(self, items): return self.service.call('prefetch',{'items':items})
    def on_hook_message_received(self, message): return self.service.call('message',{'message':message})
    def on_retranslate_requested(self): return self.service.call('retranslate',{})
    def refresh_current_display_from_cache(self): return self.service.call('refresh',{})
    def names_edited(self, game_id): return self.service.call('names_edited',{'game_id':game_id})
    def interface_names_changed(self, game_id):
        return self.service.call('names_edited',{'game_id':game_id,'automatic':True})
    def sync_rpgmaker_shortcuts(self): return self.service.call('shortcuts',{})
    def mark_hook_runtime_ready(self): return self.service.call('ready',{})
    def acquire_foreground_job(self): return self.service.call('foreground',{'acquire':True})
    def release_foreground_job(self):
        try: return self.service.call('foreground',{'acquire':False})
        except ServiceError as error:
            if error.code not in {'PLUGIN_STOPPED','SERVICE_UNAVAILABLE'}: raise
    def close(self): pass
