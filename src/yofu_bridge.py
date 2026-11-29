"""YOFU's ASAR resources, reversible renderer patch, and local bridge."""
from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import struct
import tempfile
import threading

from core.dialogue_identity import script_entry
from application_paths import application_data_dir


ENGINE = 'yofu'
ORIGIN = 'app://game'
ENTRY = 'assets/index-Cjozof-0.js'
KNOWN = {'1.2.0': '5b66514239ba58d79e53e67175b3137f312b918eb1dab2500d929511bc747e93'}
SCENARIOS = ('scenarios/index', 'm0/scenarios', 'chapter1/scenarios', 'codex/scenarios')
MARKER = b'// RenpyLens YOFU renderer patch '
CONFIG = b'const __rlYofuConfig = '
MAX_PAYLOAD = 1024 * 1024
MAX_FONT_BYTES = 64 * 1024 * 1024
EVENTS = {'hook_ready', 'runtime_ready', 'current', 'font_update', 'prefetch', 'menu_selected', 'route_invalidated',
          'presentation_ready', 'presentation_snapshot', 'presentation_result'}


class Archive:
    def __init__(self, path):
        self.path = path
        with path.open('rb') as stream:
            prefix, header, _, length = struct.unpack('<4I', stream.read(16))
            if prefix != 4 or not 0 < length <= header - 8 < 32 * 1024**2:
                raise ValueError('Invalid YOFU archive header')
            self.tree = json.loads(stream.read(length))
        self.start = 8 + header
        self.size = path.stat().st_size

    def read(self, name, *, limit=32 * 1024**2):
        node = self.tree
        for part in name.split('/'):
            node = node['files'][part]
        offset, length = int(node['offset']), int(node['size'])
        if not 0 <= offset or not 0 <= length <= limit or self.start + offset + length > self.size:
            raise ValueError('Invalid YOFU archive entry')
        with self.path.open('rb') as stream:
            stream.seek(self.start + offset)
            data = stream.read(length)
        if len(data) != length:
            raise ValueError('Truncated YOFU archive entry')
        return data


def _bundle(executable):
    path = Path(executable)
    archive = Archive(path.parent / 'resources' / 'app.asar')
    package = json.loads(archive.read('package.json', limit=65536))
    version = package.get('version')
    if package.get('name') != 'yofu-game' or version not in KNOWN:
        raise ValueError('Unsupported YOFU release')
    source = archive.read('app/' + ENTRY)
    if hashlib.sha256(source).hexdigest() != KNOWN[version]:
        raise ValueError('Unrecognized YOFU renderer build')
    return archive, package, source


def detect(executable):
    if Path(executable).suffix.lower() == '.exe':
        try:
            _, package, _ = _bundle(executable)
            return package['version'], package.get('productName', '')
        except (OSError, ValueError, TypeError, KeyError, AttributeError, struct.error):
            pass
    return None


def _patch_path(target):
    return Path(target.root_dir) / 'resources' / 'patch' / ENTRY


def _owned_config(path):
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    marker, _, body = data.partition(b'\n')
    if marker != MARKER + hashlib.sha256(body).hexdigest().encode('ascii'):
        raise ValueError(f'Existing YOFU override is not owned by RenpyLens: {path}')
    config = body.split(b'\n', 1)[0]
    if not config.startswith(CONFIG) or not config.endswith(b';'):
        raise ValueError('Invalid YOFU bridge configuration')
    return json.loads(config[len(CONFIG):-1])


def _replace(source, anchor, replacement):
    if source.count(anchor) != 1:
        raise ValueError('Unexpected YOFU renderer structure')
    return source.replace(anchor, replacement, 1)


def patch_bundle(source, guest, config):
    anchors = (
        (b'const T=C.all();o.bind(T),', b'const T=C.all();o.bind(T),__rlYofu.bind(T,Ke),'),
        (b'const T=c[u];if(this.isControlCommand(T.cmd))',
         b'const T=c[u];__rlYofu.step(this,c,u);if(this.isControlCommand(T.cmd))'),
        (b'i[u]=u in c?gg(o[u],c[u]):o[u];return i}return n}',
         b'i[u]=u in c?gg(o[u],c[u]):o[u];return __rlYofu.withSource(i,n)}return n}'),
        (b'await Ke.getState().show(xi(b),k,{wid:u})',
         b'await Ke.getState().show(xi(b),k,{wid:u,__rlSource:__rlYofu.originalLine(o,G_)})'),
        (b'w.map((z,L)=>({text:z.text,goto:String(L)}))',
         b'w.map((z,L)=>__rlYofu.withSource({text:z.text,goto:String(L)},z))'),
        (b'"data-testid":"msg-body",children:', b'"data-testid":"msg-body",dir:"auto",children:'),
        (b'style:i_,"data-choice-text":"true",children:',
         b'style:{...i_,fontFamily:__rlYofu.font("choice-"+o,D.font.label)},"data-choice-text":"true",dir:"auto",children:'),
        (b'fontFamily:P,color:z?', b'fontFamily:__rlYofu.font("dialogue",P),color:z?'),
        (b'fontFamily:D.font.heading,fontWeight:800,fontSize:"calc(17px * var(--ui-scale))",letterSpacing:',
         b'fontFamily:__rlYofu.font("speaker",D.font.heading),fontWeight:800,fontSize:"calc(17px * var(--ui-scale))",letterSpacing:'),
        (b'whiteSpace="pre-wrap",c.style.width=`${a.bodyWidthPx}px`',
         b'whiteSpace="pre-wrap",c.dir="auto",c.style.width=`${a.bodyWidthPx}px`'),
        (b'z=m.useRef(i);U.current=j,m.useLayoutEffect',
         b'z=m.useRef(i),[rlFontRevision,rlSetFontRevision]=m.useState(0);U.current=j,m.useLayoutEffect'),
        (b're.observe(Q),window.addEventListener("resize",fe),()=>{re.disconnect(),window.removeEventListener("resize",fe)}',
         b're.observe(Q),window.addEventListener("resize",fe),'
         b'window.addEventListener("renpylens-yofu-font",rlRefresh),()=>{re.disconnect(),'
         b'window.removeEventListener("resize",fe),window.removeEventListener("renpylens-yofu-font",rlRefresh)}'),
        (b'fe();const re=new ResizeObserver(fe);return re.observe(Q)',
         b'const rlRefresh=()=>{fe();rlSetFontRevision(value=>value+1)};fe();'
         b'const re=new ResizeObserver(fe);return re.observe(Q)'),
        (b'F5(n,{...b,maxLines:o}),[n,b,o]', b'F5(n,{...b,maxLines:o}),[n,b,o,rlFontRevision]'),
    )
    for anchor, replacement in anchors:
        source = _replace(source, anchor, replacement)
    body = CONFIG + json.dumps(config).encode('ascii') + b';\n' + guest + b'\n' + source
    return MARKER + hashlib.sha256(body).hexdigest().encode('ascii') + b'\n' + body


def _write_patch(target, config, *, initial=False):
    _, _, source = _bundle(target.exe_path)
    path = _patch_path(target)
    existing = _owned_config(path)
    if initial and existing is not None:
        return
    html = path.parent.parent / 'index.html'
    if html.exists() and ('./' + ENTRY) not in html.read_text(encoding='utf-8'):
        raise ValueError('The YOFU index.html override uses a different entry module')
    from i18n import resource_path
    contents = patch_bundle(source, Path(resource_path('assets', 'YofuBridge.js')).read_bytes(), config)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(contents)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def install(target, _options):
    try:
        _write_patch(target, {}, initial=True)
        return True, 'YOFU bridge installed'
    except (OSError, ValueError, KeyError, struct.error) as error:
        return False, str(error)


def uninstall(target):
    try:
        path = _patch_path(target)
        if _owned_config(path) is not None:
            path.unlink()
        return True, 'YOFU bridge removed'
    except (OSError, ValueError) as error:
        return False, str(error)


def scan(target, receive, check, cancelled, progress):
    archive, _, _ = _bundle(target.exe_path)
    scenarios = {}
    for index, name in enumerate(SCENARIOS):
        check()
        if cancelled():
            return
        scenarios.update(json.loads(archive.read(f'app/data/{name}.json')))
        progress(index + 1, len(SCENARIOS), name)

    def rows(commands, label, path=()):
        for index, command in enumerate(commands):
            position = (*path, index)
            kind = command.get('cmd')
            wid = command.get('wid') or list(position)
            if kind in ('text', 'text_when', 'warning') and isinstance(command.get('text'), str):
                yield script_entry({'source':command['text'], 'speaker':command.get('name') or '',
                                    'entry_type':'dialogue'}, ENGINE, {'label':label, 'wid':wid})
            for choice_index, option in enumerate(command.get('choices') or ()):
                if isinstance(option.get('text'), str):
                    yield script_entry({'source':option['text'], 'speaker':'', 'entry_type':'choice'},
                                       ENGINE, {'label':label, 'wid':wid, 'choice_index':choice_index})
                if isinstance(option.get('commands'), list):
                    yield from rows(option['commands'], label, (*position, 'choices', choice_index))
            for field in ('then', 'else', 'elseCommands', 'commands'):
                if isinstance(command.get(field), list):
                    yield from rows(command[field], label, (*position, field))

    chunk = []
    for label, commands in scenarios.items():
        check()
        if cancelled():
            return
        for row in rows(commands, label):
            if row['source'].strip():
                chunk.append(row)
            if len(chunk) == 250:
                receive(chunk)
                chunk = []
    if chunk:
        receive(chunk)


class _Handler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(3)
        super().setup()

    def log_message(self, *_args):
        pass

    def _authorized(self):
        return (self.headers.get('Origin') == ORIGIN and
                secrets.compare_digest(self.path.encode('ascii', 'replace'), self.server.route))

    def _reply(self, status, data=None):
        raw = json.dumps(data, ensure_ascii=False).encode('utf-8') if data is not None else b''
        self.send_response(status)
        if status < 400:
            self.send_header('Access-Control-Allow-Origin', ORIGIN)
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
            self.send_header('Access-Control-Allow-Headers', 'content-type')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        try:
            self.end_headers()
            if raw:
                self.wfile.write(raw)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            # Reload and shutdown can abort an outstanding long poll.
            pass

    def do_OPTIONS(self):
        self._reply(204 if self._authorized() else 403)

    def do_GET(self):
        if self._authorized():
            return self._reply(200, self.server.bridge.take_controls())
        route, separator, resource = self.path.rpartition('/fonts/')
        if (not separator or len(resource) != 32 or self.headers.get('Origin') != ORIGIN or
                not secrets.compare_digest(route.encode('ascii', 'replace'), self.server.route)):
            return self._reply(403)
        asset = self.server.bridge.font_asset(resource)
        if asset is None:
            return self._reply(404)
        path, signature = asset
        try:
            with path.open('rb') as stream:
                if self.server.bridge.font_signature(os.fstat(stream.fileno())) != signature:
                    return self._reply(404)
                self.send_response(200)
                self.send_header('Access-Control-Allow-Origin', ORIGIN)
                self.send_header('Cache-Control', 'private, max-age=3600, immutable')
                self.send_header('Content-Type', 'font/ttf' if path.suffix.lower() == '.ttf' else 'font/otf')
                self.send_header('Content-Length', str(signature[0]))
                self.end_headers()
                shutil.copyfileobj(stream, self.wfile, length=128 * 1024)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass
        except FileNotFoundError:
            self._reply(404)

    def do_POST(self):
        if not self._authorized():
            return self._reply(403)
        if self.headers.get_content_type() != 'application/json':
            return self._reply(415)
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_PAYLOAD:
                return self._reply(413)
            packet = json.loads(self.rfile.read(size))
            events = packet['events']
            if not isinstance(events, list) or not 0 < len(events) <= 32 or any(
                not isinstance(event, dict) or event.get('type') not in EVENTS for event in events
            ):
                raise ValueError('Invalid bridge events')
        except (ValueError, TypeError, KeyError):
            return self._reply(400)
        self._reply(200, {'accepted':self.server.bridge.accept(packet.get('epoch'), events)})


class _Server(ThreadingHTTPServer):
    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class Bridge:
    def __init__(self, target, session_id, receive, count):
        self.target, self.session_id, self.receive = target, session_id, receive
        self.prefetch_policy = None
        self._count = count
        self._lookahead = 0
        self._condition = threading.Condition()
        self._controls = []
        self._connected = threading.Event()
        self._server = None
        self._process = None
        self._epoch = secrets.token_hex(16)
        self._font_root = (Path(application_data_dir()) / 'fonts').resolve()
        self._font_assets = {}

    @property
    def connected(self):
        return self._connected.is_set()

    @property
    def pid(self):
        return self._process.pid if self._process else 0

    def poll(self):
        return self._process.poll() if self._process else 0

    def _limits(self):
        return self.prefetch_policy.sizes(self._count)['lookahead'] if self.prefetch_policy else self._count

    @property
    def prefetch_count(self):
        return self._count

    @prefetch_count.setter
    def prefetch_count(self, count):
        self._count = count
        self._lookahead = self._limits()

    def _queue(self, payload):
        with self._condition:
            if not self._server:
                raise RuntimeError('YOFU bridge is closed')
            if len(self._controls) >= 128:
                raise RuntimeError('YOFU renderer is not receiving commands')
            self._controls.append(payload)
            self._condition.notify()

    def presentation(self, message):
        if message.get('session_id') != self.session_id:
            raise ValueError('The YOFU session changed')
        if message.get('action') in ('apply', 'prepare'):
            message = {**message, 'units':[self._font_unit(unit) for unit in message.get('units', ())]}
        self._queue({'command':'presentation', **message})

    @staticmethod
    def font_signature(stat):
        return stat.st_size, stat.st_mtime_ns, stat.st_ino

    def font_asset(self, resource):
        with self._condition:
            return self._font_assets.get(resource)

    def _font_unit(self, unit):
        row = {**unit, 'fallback_fonts':[self._font_descriptor(font) for font in unit.get('fallback_fonts', ())]}
        if unit.get('speaker'):
            row['speaker'] = self._font_unit(unit['speaker'])
        return row

    def _font_descriptor(self, descriptor):
        family = {'family':descriptor['family']}
        path = Path(descriptor['path']).resolve()
        private_dirs = (self._font_root / 'static', self._font_root / 'resources')
        if path.parent not in private_dirs or path.suffix.lower() not in ('.ttf', '.otf'):
            return family
        try:
            signature = self.font_signature(path.stat())
        except OSError:
            return family
        if not 0 < signature[0] <= MAX_FONT_BYTES:
            return family
        resource = hashlib.sha256(repr((path, signature)).encode('utf-8')).hexdigest()[:32]
        with self._condition:
            if len(self._font_assets) >= 128 and resource not in self._font_assets:
                return family
            self._font_assets[resource] = (path, signature)
        return {**family, 'resource':resource, 'exclude':descriptor.get('exclude', '')}

    def take_controls(self):
        with self._condition:
            self._condition.wait_for(lambda: self._controls or not self._server, timeout=.75)
            controls, self._controls = self._controls, []
        return {'epoch':self._epoch, 'controls':controls, 'lookahead':self._lookahead}

    def accept(self, epoch, events):
        if epoch != self._epoch or not self._server:
            return False
        for event in events:
            if event['type'] == 'hook_ready':
                self._connected.set()
            self.receive({**event, 'session_id':self.session_id, 'engine':ENGINE,
                          'graph_id':self._epoch, 'protocol_version':3})
        return True

    def start(self, executable, *, arguments='', working_directory=None, attach=False, pid=None):
        from injector import launch_game, running_game_pids
        from i18n import tr
        from process_runtime import RunningGameProcess
        import psutil

        restart = str(tr('dialog.hook_restart_required', engine='YOFU'))
        config = _owned_config(_patch_path(self.target)) if attach else {}
        if attach and not config:
            raise RuntimeError(restart)
        self._lookahead = self._limits()
        token = config.get('token') or secrets.token_urlsafe(32)
        server = _Server(('127.0.0.1', config.get('port', 0)), _Handler)
        server.route = ('/' + token).encode('ascii')
        server.bridge = self
        self._server = server
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval':.1}, daemon=True).start()
        try:
            if attach:
                running = running_game_pids(executable)
                pid = pid if pid in running else next(iter(running), None)
                if not pid:
                    raise RuntimeError(restart)
                process = psutil.Process(pid)
                for parent in process.parents():
                    if os.path.normcase(parent.exe()) != os.path.normcase(executable):
                        break
                    process = parent
                if not self._connected.wait(2):
                    raise RuntimeError(restart)
                self._process = RunningGameProcess(process)
            else:
                _write_patch(self.target, {'port':server.server_port, 'token':token})
                self._process = launch_game(executable, arguments, working_directory)
                if self._process is None:
                    raise RuntimeError('Could not start the YOFU game')
        except BaseException:
            self.close()
            raise

    def close(self):
        with self._condition:
            server, self._server = self._server, None
            self._controls.clear()
            self._font_assets.clear()
            self._connected.clear()
            self._condition.notify_all()
        if server:
            server.shutdown()
            server.server_close()
