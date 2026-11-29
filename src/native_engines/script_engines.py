"""Host adapters for KAG and System4, sharing protocol and scan contracts."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import struct
import sys

from settings_constraints import SETTING_CONSTRAINTS

from .frida_bridge import FridaBridge
from .ain import decrypt, normalize as normalize_system4, text_codec
from .kag import KagIndex, normalize as normalize_kag
from .system4 import System4Index


SCRIPT_ENGINES = {'kirikiri2', 'system4'}
LABELS = {'kirikiri2': 'KiriKiri 2', 'system4': 'AliceSoft System 4.x'}
SYSTEM4_CURSOR_VM = '075c03f70d912355802ecc5ff4c57f386c2e6b6b020a8b2f8f7cd2449dded6f2'


def system4_settings(executable):
    root = Path(executable).parent
    ini = root / 'AliceStart.ini'
    if not ini.is_file():
        ini = root / 'System40.ini'
        if not ini.is_file():
            return {}
    raw = ini.read_bytes()
    settings = {}
    # Translated INIs can mix Japanese comments and localized values. Decode
    # each quoted value, and resolve resource encodings against real filenames.
    for match in re.finditer(rb'(?m)^\s*(\w+)\s*=\s*"([^"\r\n]*)"', raw):
        key, value = match[1].decode('ascii').casefold(), match[2]
        decoded = []
        for codec in ('utf-8', 'cp932', 'gbk'):
            try:
                decoded.append(value.decode(codec))
            except UnicodeDecodeError:
                pass
        if key == 'codename':
            resolved = [name for name in decoded if (root / name).is_file()]
            settings[key] = resolved[0] if resolved else value.decode(text_codec([value]), errors='replace')
        else:
            settings[key] = value.decode(text_codec([value]), errors='replace')
    return settings


def has_system4_vm_cursor(executable):
    try:
        settings = system4_settings(executable)
        if settings.get('mainvm','').casefold() != 'sys42vm':
            return False
        folder = Path(executable).parent / settings.get('dll','DLL')
        return hashlib.sha256((folder/'Sys42VM.dll').read_bytes()).hexdigest() == SYSTEM4_CURSOR_VM
    except OSError:
        return False


def _pe_fields(path):
    import pefile
    try:
        pe = pefile.PE(str(path), fast_load=True)
    except (OSError, pefile.PEFormatError):
        return {}
    try:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
        fields = {}
        for group in getattr(pe, 'FileInfo', []) or []:
            for info in group:
                for table in getattr(info, 'StringTable', []):
                    fields.update({k.decode('ascii'): v.decode('utf-8', errors='replace') for k,v in table.entries.items()})
        return fields
    finally:
        pe.close()


def _kiri_z(fields):
    return bool(re.search(r'TVP\(KIRIKIRI\)\s*Z\s+core', fields.get('FileDescription', ''), re.I))


def detect(executable):
    path = Path(executable)
    if path.suffix.casefold() != '.exe':
        return None
    archives = list(path.parent.glob('*.xp3'))
    settings = system4_settings(path)
    loose = (path.parent / 'scenario').is_dir() or any(path.parent.glob('*.ks'))
    loose_project = (path.parent / 'data' / 'startup.tjs').is_file()
    if not archives and not settings and not loose and not loose_project:
        return None
    try:
        with path.open('rb') as stream:
            header = stream.read(64)
            if len(header) < 64 or header[:2] != b'MZ':
                return None
            stream.seek(struct.unpack_from('<I', header, 60)[0])
            pe = stream.read(6)
            if pe not in (b'PE\0\0\x4c\x01', b'PE\0\0\x64\x86'):
                return None
            x86 = pe[4:] == b'\x4c\x01'
        boot = settings.get('bootname', '')
        code = settings.get('codename', '')
        # Do not register startup.exe, ResetConfig, or a patcher as the player.
        player = bool(boot and path.stem.casefold() == Path(boot).stem.casefold())
        if not boot and code:
            player = _pe_fields(path).get('FileDescription', '').casefold() == 'system40'
        if x86 and player and code:
            ain = path.parent / code
            if ain.parent.resolve() == path.parent.resolve() and ain.is_file():
                with ain.open('rb') as stream:
                    magic = stream.read(8)
                    if magic[:4] in {b'AI2\0', b'VERS'} or decrypt(magic)[:4] == b'VERS':
                        return 'system4', '', path.stem
        if archives or loose or loose_project:
            fields = _pe_fields(path)
            if _kiri_z(fields):
                return 'kirikiri2', 'Z ' + fields.get('FileVersion', ''), path.stem
            if x86 and (archives or loose) and re.search(r'TVP\(KIRIKIRI\)\s*2\s+core', fields.get('FileDescription', ''), re.I):
                return 'kirikiri2', fields.get('FileVersion', ''), path.stem
    except (OSError, ValueError, struct.error):
        return None
    return None


def check_backend(engine):
    if sys.platform != 'win32':
        return False, f'{LABELS[engine]} capture currently requires Windows'
    try:
        import frida  # noqa: F401
    except ImportError:
        return False, f'{LABELS[engine]} capture requires frida'
    return True, f'{LABELS[engine]} bridge ready'


def script_index(executable, engine, check=lambda: None, progress=lambda *args: None):
    if engine == 'kirikiri2':
        return KagIndex(executable, check, progress, kiri_z=_kiri_z(_pe_fields(Path(executable))))
    if engine == 'system4':
        settings = system4_settings(executable)
        return System4Index(Path(executable).parent / settings['codename'], check, progress)
    raise ValueError(f'Unsupported script engine: {engine}')


def scan(executable, engine, check=lambda: None, progress=lambda *args: None):
    progress(0, 0, LABELS[engine])
    index = script_index(executable, engine, check, progress)
    rows = list(index.scan())
    for number, row in enumerate(rows):
        check()
        if number % 200 == 0:
            progress(number, len(rows), LABELS[engine])
        yield row
    progress(len(rows), len(rows), LABELS[engine])


class ScriptEngineBridge(FridaBridge):
    def __init__(self, session_id, source_path, receive, engine, prefetch_count=0):
        super().__init__(session_id, source_path, receive)
        self.engine = engine
        self.engine_label = LABELS[engine]
        self.index = None
        self.prefetch_count = prefetch_count
        self._last_visit = None
        self._pending = []
        self._choices = []
        self._vm_enabled = False
        self._vm_page = None

    def start(self, exe_path, **options):
        self.index = script_index(exe_path, self.engine)
        self._vm_enabled = (self.engine == 'system4' and has_system4_vm_cursor(exe_path)
                            and self.index.ain.version == 4)
        return super().start(exe_path, **options)

    def _source(self):
        config = self.index.runtime_config()
        source = super()._source()
        if self.engine == 'kirikiri2':
            config['presentation'] = self.source_path.with_name('KiriKiri2Presentation.tjs').read_text('utf-8-sig')
            if config.pop('kiri_z', False):
                config['kiri_z_runtime'] = self.source_path.with_name('KiriKiriZRuntime.tjs').read_text('utf-8-sig')
            source += '\n' + self.source_path.with_name('KiriKiri2Presentation.js').read_text('utf-8-sig')
        elif self.engine == 'system4':
            parts_presenter = any(part.get('presentation') for part in config.get('parts_libraries', ()))
            if config.get('sprite_presentation_libraries') or parts_presenter:
                source = self.source_path.with_name('System4SpritePresentation.js').read_text('utf-8-sig') + '\n' + source
            if parts_presenter:
                source = self.source_path.with_name('System4PartsPresentation.js').read_text('utf-8-sig') + '\n' + source
            if self._vm_enabled:
                code = self.index.ain.code
                config['vm_cursor'] = {'length':len(code), 'sha256':hashlib.sha256(code).hexdigest()}
        return 'globalThis.RENPYLENS_SCRIPT=' + json.dumps(config, ensure_ascii=True) + ';\n' + source

    def _before_detach(self):
        if self._script:
            self._script.exports_sync.shutdown()

    def _envelope(self, kind, **fields):
        self._sequence += 1
        return dict(type=kind, engine=self.engine, protocol_version=3, session_id=self.session_id,
                    graph_id=self.graph_id, event_seq=self._sequence, state_version=self._sequence, **fields)

    def _packet(self, payload):
        kind = payload.get('type')
        if kind in {'presentation_ready', 'presentation_snapshot', 'presentation_result'}:
            return self._envelope(kind, **{key:value for key,value in payload.items() if key!='type'})
        if kind == 'bridge_error':
            return self._envelope(kind, message=payload['message'])
        if kind == 'hook_ready':
            return self._envelope(kind)
        if kind == 'vm_message' and self._vm_enabled:
            pc, index = payload.get('pc'), payload.get('message_index')
            self._vm_page = (self.index.vm_anchor(pc,index,payload.get('opcode'))
                             if self.prefetch_count > 0 and type(pc) is int and type(index) is int else None)
            return None
        if kind == 'position_reset':
            self._last_visit = None
            self._pending = []; self._choices = []
            self._vm_page = None
            reason = payload.get('reason')
            return self._envelope('route_invalidated', **({'reason':reason} if reason else {}))
        if kind == 'menu_end':
            self._last_visit = None
            self._choices = []
            self._vm_page = None
            return self._current('', '', [])
        if kind != 'dialogue':
            return None
        normalize = normalize_kag if self.engine == 'kirikiri2' else normalize_system4
        value = payload.get('text', '')
        if isinstance(value, list):
            try:
                value = bytes(value).decode(self.index.codec)
            except UnicodeDecodeError:
                # A System4 copy can belong to a binary/UI buffer. The AIN
                # message corpus was already decoded strictly when indexing.
                return None
        screen = payload.get('screen_text') is True
        value = value if screen else normalize(value)
        vm_page, self._vm_page = self._vm_page, None
        choices = []
        for caption in payload.get('choices', []):
            if caption is None:
                choices.append(None)
                continue
            raw = str(caption)
            choices.append(raw if screen or (raw and not raw.strip()) else normalize(raw))
        has_choices = any(c is not None and c != '' for c in choices)
        if not value and not has_choices:
            return None
        visit = payload.get('visit')
        identity = (visit, value, payload.get('speaker', ''), tuple(choices))
        if visit is not None and identity == self._last_visit:
            return None
        self._last_visit = identity
        speaker = normalize(str(payload.get('speaker') or ''))
        if vm_page is not None and value and not has_choices:
            row = vm_page[0]
            if normalize(value) == row['source'] and (not speaker or speaker == row['speaker']):
                self._pending = []; self._choices = []
                positioned = dict(payload,screen_text=False,location=self.index.vm_location(row))
                return self._current(row['source'],row['speaker'],[],positioned,vm_page)
        if screen:
            # A composed screen is already complete; the offline index cannot
            # expand it or turn its displayed text into inferred choices.
            self._choices = []
            return self._current(value, speaker, choices, payload)
        rows = self.index.by_text.get(value, [])
        source = value
        if self.engine == 'system4' and value:
            # Advance only actual, ordered fragments. Unrelated assignments do
            # not erase a partially observed page (e.g. a voice filename).
            candidates = self.index.fragments.get(value, [])
            updated = [(r, next_i + 1) for r, next_i in self._pending
                       if next_i < len(r['fragments']) and normalize(r['fragments'][next_i]) == value]
            updated += [(r, i + 1) for r, i in candidates if i == 0 and len(r['fragments']) > 1]
            complete = [r for r, i in updated if i == len(r['fragments'])]
            if updated:
                self._pending = [(r, i) for r, i in updated if i < len(r['fragments'])]
            if complete and len({r['source'] for r in complete}) == 1:
                rows = complete
                source = complete[0]['source']
            elif not rows and not payload.get('screen_text'):
                # A generic string copy alone is not evidence of display.
                return None
        if rows:
            names = {r['speaker'] for r in rows if r['entry_type'] == 'dialogue'}
            if not speaker and len(names) == 1:
                speaker = next(iter(names))
        if not has_choices and rows and all(r['entry_type'] == 'choice' for r in rows):
            if value not in self._choices:
                self._choices.append(value)
            choices = self._choices[:]
            source = ''
        else:
            self._choices = []
        return self._current(source, speaker, choices, payload)

    def _current(self, source, speaker, choices, payload=None, vm_page=None):
        screen = bool((payload or {}).get('screen_text'))
        # Enumerate capture slots before omitting image-only/empty captions.
        # These ordinals do not identify semantic engine branches.
        segments = [{'source':c, 'display_text':c, 'choice_index':i,
                     'edge_id':f'{self._sequence}:{i}'} for i,c in enumerate(choices)
                    if c is not None and c != '']
        metadata = self.dialogue_metadata(payload or {})
        prefetch = []
        limit = min(self.prefetch_count, SETTING_CONSTRAINTS['prefetch_count']['max'])
        if (self.engine == 'kirikiri2' and limit > 0 and source and not segments and not screen
                and (payload or {}).get('linear_boundary') is True and metadata.get('location')):
            prefetch = self.index.prefetch(metadata['location'], source, speaker, limit)
        elif vm_page is not None and limit > 0:
            prefetch = self.index.prefetch(vm_page, limit)
        return self._envelope('current', menu_active=bool(segments), screen_text=screen,
            **metadata,
            current_segment={'source':source, 'display_text':source, 'who':speaker,
                             'character_id':self.engine + ':' + speaker if speaker else '',
                             'screen_text':screen} if source else {},
            choice_segments=segments, prefetch=prefetch)
