"""System3.9 SACT text sprites on the existing screen-text transport."""
import json
import logging

from gdi_text_bridge import GdiTextBridge, check_backend
from native_engines.frida_bridge import FridaBridge
from native_engines.system39 import system39_contract, system39_scenario


class System39Bridge(GdiTextBridge):
    def __init__(self, session_id, source_path, receive, prefetch_count=0):
        super().__init__(session_id, source_path, receive, 'system39')
        self.capture_support={'supported':True,'episodes':0}
        self._current_surface = None
        self._prefetch_page = None
        self._scenario = None
        self.prefetch_count = prefetch_count

    def start(self, exe_path, **options):
        self._current_surface = None
        self._prefetch_page = None
        self._presentation_page = None
        self.contract=system39_contract(exe_path)
        self._scenario, route = system39_scenario(exe_path)
        if route:
            self.contract['route'] = {**route, 'limit': self.prefetch_count}
        return super().start(exe_path, **options)

    def _source(self):
        presentation = (self.source_path.with_name('System39Presentation.js').read_text('utf-8')+'\n'
                        if self.contract.get('presentation') else '')
        return ('globalThis.RENPYLENS_SYSTEM39='+json.dumps(self.contract)+';\n'+
                self.source_path.with_name('NativeTextRuntime.js').read_text('utf-8')+'\n'+presentation+FridaBridge._source(self))

    def presentation(self, message):
        if message.get('action') == 'apply':
            from native_engines.alice_presentation import page_mask

            source = self._current_surface
            units = [dict(unit, native_mask=page_mask(unit.get('translation'), unit.get('width'),
                       unit.get('height'), unit.get('size'), unit.get('fallback_fonts', [])))
                     for unit in message.get('units', ()) if source and (unit.get('id'), unit.get('source')) == source[:2]]
            message = {**message, 'units': units}
        return super().presentation(message)

    def _screen_route(self, proof):
        if not self._scenario or not self._prefetch_page or not proof:
            return None
        current, encoding = self._prefetch_page
        return self._scenario.route(proof, current['current_segment']['source'], encoding, self.prefetch_count)

    def _packet(self, payload):
        if payload.get('type')=='system39_diagnostic':
            self.capture_support.update(supported=payload.get('event')=='restored',
                episodes=payload.get('episode',0))
            if payload.get('event')=='unsupported':
                self.capture_support['last_limitation']=dict(payload)
            else:
                self.capture_support['last_recovery']=dict(payload)
                self.capture_support.setdefault('last_limitation',{}).update(count=payload.get('count',0))
            logging.getLogger(__name__).info('SACT capture support: %s',json.dumps(payload,ensure_ascii=False))
            return None
        if payload.get('type') == 'system39_lookahead':
            if not self._prefetch_page:
                return None
            current, _ = self._prefetch_page
            if (current['history_position'].get('visit') != payload.get('visit') or
                    current.get('verified_screen_prefetch')):
                return None
            result = self._screen_route(payload.get('route'))
            if not result or not result[1]:
                return None
            self._prefetch_page = None
            self._sequence += 1
            return dict(type='prefetch', engine=self.engine, protocol_version=3, session_id=self.session_id,
                        graph_id=self.graph_id, event_seq=self._sequence, state_version=current['state_version'],
                        history_position=current['history_position'], node_id=current.get('node_id', ''),
                        what=current['current_segment']['source'], who=current['current_segment']['who'],
                        screen_text=True, verified_screen_prefetch=True, prefetch=result[1])
        if payload.get('type') == 'render_page':
            packet = super()._packet(payload)
            self._current_surface = ((payload['visit'], packet['current_segment']['source'],
                                      packet['current_segment'].get('typography', {})) if packet else None)
            self._presentation_page = (payload['visit'], packet['state_version']) if packet else None
            self._prefetch_page = None
            if packet and self._scenario and len(payload['rows']) == 1:
                row = payload['rows'][0]
                encoding = row.get('encoding') or {128: 'cp932', 134: 'gbk'}.get(row.get('charset'))
                self._prefetch_page = packet, encoding
                route = self._screen_route(payload.get('route'))
                if route:
                    location, successors = route
                    packet['location'] = location
                    if successors:
                        packet.update(prefetch=successors, verified_screen_prefetch=True)
            return packet
        if payload.get('type') == 'presentation_snapshot' and payload.get('units'):
            source = self._current_surface
            if not source or not source[1] or source[0] != payload.get('visit'):
                return None
            payload = {**payload, 'units': [{**unit, 'source':source[1], 'display_text':source[1],
                                            'typography':source[2]} for unit in payload['units']]}
        return super()._packet(payload)
