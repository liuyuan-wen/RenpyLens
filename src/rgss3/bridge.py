"""RGSS3 observer transport and protocol v3 conversion."""
import base64
from collections import OrderedDict
from core.hook_protocol import LatestForecast
from hashlib import sha256
import json
import re
import zlib
from .detection import settings
from .marshal import loads, plain, text
from .resources import Resources
from .text import segment
from native_engines.frida_bridge import FridaBridge


# Method-body fingerprints of the stock interpreter call/return contract.
# The game-side check still verifies their active Ruby source locations.
_COMMON_POLICY_METHODS = {
    'initialize': 'fbbdbc5d8ec34bb74e88816c4795901e1aab765a457a5d96884a57d2551e996c',
    'clear': '6e0e9d606437aba2fd8d8ba2dd2917d68fc0f2adedc8ccae4c75edd83306e320',
    'setup': '9da5292b9e095378b80fdc2b82e4a0b9ccc5f9066367f0a62557eb52e047f68c',
    'run': 'c671728f1e8fe8adf6768effad9e437aa2aa090f7f0bad534dad1d5633d5a0ff',
    'same_map?': 'fbb44782d9a6d61542a746f38e487f39c1cf5d70b0147b3b3e1e79f639cdc5b3',
    'command_115': '158338038e901cc3cfb5d2906b4b91da2ade31c36fa01a7e17e01eb22485b132',
    'command_117': '0cef736e0ea7a0a27a41b38ae676430d112063779acaf058dd80b5b1c7282166',
    'execute_command': 'd804ab4d78ba8482475c09aec7370c5ced30ad962bc9079c521a8c9c7c1fb8d4',
}


def common_policy_lines(game):
    try:
        scripts = loads(Resources(game.executable).read(game.scripts))
        candidates = [row for row in scripts if text(row[1]) == 'Game_Interpreter']
        if len(candidates) != 1:
            return []
        source = zlib.decompress(candidates[0][2]).decode('utf-8-sig').replace('\r\n', '\n')
    except (ValueError, OSError, TypeError, KeyError, IndexError, zlib.error):
        return []
    lines = []
    for method, fingerprint in _COMMON_POLICY_METHODS.items():
        matches = list(re.finditer(r'^  def ' + re.escape(method) + r'(?:\([^\n)]*\))?[ \t]*\n(.*?)^  end\b',
                                   source, re.M | re.S))
        if len(matches) != 1:
            return []
        match = matches[0]
        body = '\n'.join(line.strip() for line in match[1].splitlines() if line.strip() and not line.strip().startswith('#'))
        if sha256(body.encode()).hexdigest() != fingerprint:
            return []
        lines.append([method, source.count('\n', 0, match.start()) + 1])
    return lines


class RGSS3Bridge(FridaBridge):
    engine_label = 'RPG Maker VX Ace (RGSS3)'

    def __init__(self, session_id, source_path, receive, prefetch_count=10):
        super().__init__(session_id, source_path, receive)
        self._prefetch_count = prefetch_count
        self._last_event = None
        self._menu_id = ''
        self._menu_version = None
        self._menu_choices = {}
        self.settings = None
        self.prefetch_policy = None
        self._forecast = LatestForecast()
        self._forecast_cache = OrderedDict()
        self._forecast_page = None

    @property
    def prefetch_count(self):
        return self._prefetch_count

    @prefetch_count.setter
    def prefetch_count(self, value):
        self._forecast.invalidate()
        self._forecast_page = None
        self._prefetch_count = value

    def start(self, exe_path, **options):
        if options.get('attach'):
            raise ValueError('Close the running RGSS3 game and launch it from RenpyLens')
        self.settings = settings(exe_path)
        return super().start(exe_path, **options)

    def _source(self):
        observer = self.source_path.with_name('RGSS3Observer.rb').read_text(encoding='utf-8-sig')
        observer = observer.replace('__RENPYLENS_STOCK_COMMON_LINES__', json.dumps(common_policy_lines(self.settings)))
        observer += '\n' + self.source_path.with_name('RGSS3Presentation.rb').read_text(encoding='utf-8-sig')
        config = dict(library=self.settings.library.name, observer=observer,
                      limit=0)
        return 'globalThis.RENPYLENS_RGSS3=' + json.dumps(config) + ';\n' + super()._source()

    def _before_detach(self):
        self._forecast.invalidate()
        self._forecast_page = None
        if self._script: self._script.exports_sync.shutdown()

    def _envelope(self, kind, **fields):
        self._sequence += 1
        return dict(type=kind, engine='rpgmaker_vx_ace', protocol_version=3,
                    session_id=self.session_id, graph_id=self.graph_id,
                    event_seq=self._sequence, state_version=fields.pop("state_version", self._sequence), **fields)

    def _packet(self, payload):
        if payload.get('type') == 'ruby_event':
            payload = plain(loads(base64.b64decode(payload['data'], validate=True)))
        kind = payload.get('type')
        if kind == '_rgss_forecast':
            if (payload['page'] != self._forecast_page or self._closed.is_set()
                    or payload['policy'] is not self.prefetch_policy
                    or payload['generation'] != self.prefetch_policy.generation):
                return None
            version, node = payload['page']
            return self._envelope('prefetch', state_version=version, node_id=node, prefetch=payload['rows'])
        if kind in ('reset', 'menu_selected', 'choices', 'hook_ready'):
            self._forecast.invalidate()
            self._forecast_page = None
        if kind == 'presentation_snapshot':
            units = []
            for raw in payload['units']:
                unit = dict(raw)
                if unit['role'] == 'choice':
                    visit = unit.pop('menu_visit', None)
                    index = unit.pop('choice_index', None)
                    if self._menu_id != f'rgss3:{visit}' or self._menu_choices.get(index) != unit['source']:
                        continue
                    unit['binding'] = {'menu_id': self._menu_id, 'choice_index': index}
                    unit['state_version'] = self._menu_version
                units.append(unit)
            return self._envelope(kind, version=payload['version'], units=units)
        if kind in {'presentation_ready', 'presentation_result'}:
            return self._envelope(kind, **{key: value for key, value in payload.items() if key != 'type'})
        if kind == 'bridge_error': return payload
        if kind == 'reset':
            self._last_event, self._menu_id = None, ''
            return self._envelope('route_invalidated', reason=payload.get('reason','load'))
        if kind == 'hook_ready': return self._envelope('hook_ready')
        visit = payload.get('visit')
        if kind == 'menu_selected':
            result = self._envelope('menu_selected', node_id=self._menu_id,
                                    choice_index=payload['choice_index'])
            self._menu_id = ''
            return result
        if kind not in ('dialogue', 'choices'): return None
        identity = (kind, visit)
        if identity == self._last_event: return None
        self._last_event = identity
        node = f'rgss3:{visit}'
        if kind == 'dialogue':
            self._menu_id = ''
            current = segment(payload['raw'], payload.get('text'), payload.get('speaker', ''), payload.get('values'))
            if not current['source']: return None
            token = self._forecast.invalidate()
            packet = self._envelope('current', node_id=node, current_segment=current, **self.dialogue_metadata(payload),
                                    choice_segments=[], prefetch=[])
            page = self._forecast_page = (packet['state_version'], node)
            snapshot = payload.get('prefetch_snapshot')
            policy, count = self.prefetch_policy, self.prefetch_count
            if snapshot and policy and count:
                generation = policy.generation
                def predict():
                    if not policy.available or policy.generation != generation:
                        return []
                    revision = sha256(json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                    key = generation, revision, count
                    if key not in self._forecast_cache:
                        rows = policy.engine('rgss3', dict(snapshot=snapshot, count=policy.sizes(count)['lookahead']),
                                             revision, lambda _: None)
                        if rows is None:
                            return []
                        self._forecast_cache[key] = rows
                        if len(self._forecast_cache) > 16:
                            self._forecast_cache.popitem(last=False)
                    return self._forecast_cache[key]
                packet['prefetch_pending'] = True
                self._forecast.submit(predict, lambda rows: self._messages.put(dict(type='_rgss_forecast', page=page,
                    policy=policy, generation=generation, rows=rows)), token)
            return packet
        self._menu_id = node
        choices = []
        for row in payload['choices']:
            item = segment(row['raw'], values=row.get('values'))
            item.update(choice_index=row['index'], node_id=node, edge_id=f'{node}:{row["index"]}',
                        enabled=row.get('enabled', True))
            if item['source']: choices.append(item)
        result = self._envelope('current', node_id=node, current_segment={}, choice_segments=choices, **self.dialogue_metadata(payload),
                               menu_active=True, prefetch=[])
        self._menu_version = result['state_version']
        self._menu_choices = {item['choice_index']: item['source'] for item in choices}
        return result
