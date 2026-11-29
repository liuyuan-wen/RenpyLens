"""Unreal text-layout observer on the shared screen-text protocol."""
import json
import sys
from threading import Thread

from native_engines.captured_text import CapturedTextBridge
from native_engines.frida_bridge import FridaBridge
from native_engines.unreal import detect_unreal, text_layout_contract


def check_backend():
    if sys.platform != "win32":
        return False, "Unreal capture currently requires Windows"
    try:
        import frida  # noqa: F401
    except ImportError:
        return False, "Unreal capture requires frida"
    return True, "Unreal text bridge ready"


class UnrealBridge(CapturedTextBridge):
    engine = "unreal4"
    engine_label = "Unreal Engine 4"

    def start(self, exe_path, **options):
        found = detect_unreal(exe_path)
        if found is None:
            raise ValueError("A validated Unreal packaged player is required")
        exe_path = str(found[0])
        if not options.get("working_directory"):
            options["working_directory"] = str(found[0].parent)
        self.contract = {**text_layout_contract(exe_path), "module": found[0].name}
        return super().start(exe_path, **options)

    def _source(self):
        dialogue = ''
        if self.contract.get('dialogue'):
            dialogue = self.source_path.with_name('UnrealDialoguePresentation.js').read_text('utf-8') + '\n'
        config = {**self.contract, 'prefetch_count': self.prefetch_count}
        return ("globalThis.RENPYLENS_UNREAL=" + json.dumps(config) + ";\n" +
                self.source_path.with_name("NativeTextRuntime.js").read_text("utf-8") + "\n" +
                dialogue + FridaBridge._source(self))

    def _before_detach(self):
        self._cleanup_deferred = False
        if self._script:
            try:
                self._cleanup_deferred = self._script.exports_sync.shutdown() is False
            except Exception:
                self._cleanup_deferred = bool(self._session and not self._session.is_detached)
                raise

    def _detach_session(self):
        if not getattr(self, '_cleanup_deferred', False):
            return super()._detach_session()
        session, script = self._session, self._script

        def finish():
            try:
                script.exports_sync.finishshutdown()
                if not session.is_detached:
                    session.detach()
            except Exception as error:
                if not session.is_detached:
                    print(f'[UnrealBridge] Native dialogue restoration failed: {error}')

        print('[UnrealBridge] Dialogue restoration is waiting for the game thread')
        Thread(target=finish, name='unreal-dialogue-restore', daemon=True).start()

    def _packet(self, payload):
        if payload.get('type') == 'author_dialogue' and self.contract.get('dialogue'):
            position = ({'screen_route': True, 'location': payload['location'],
                         'prefetch': payload.get('prefetch', [])}
                        if self.contract.get('dialogue_vtables') and payload.get('location') and payload.get('node_id')
                        else {})
            packet = super()._packet({'type': 'dialogue', 'text': payload['text'],
                                      'visit': payload['visit'], 'screen_text': True, **position})
            if packet:
                if position:
                    packet['node_id'] = payload['node_id']
                self._presentation_page = payload['visit'], packet['state_version']
            return packet
        return super()._packet(payload)
