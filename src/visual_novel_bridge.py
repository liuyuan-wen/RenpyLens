"""Thin character-stream transport on the existing screen-text protocol."""
import codecs
import json
import logging
import re
import threading

from native_engines.captured_text import CapturedTextBridge, single_typeface
from native_engines.frida_bridge import FridaBridge
from native_engines.onscripter import onscripter_pages
from native_engines.nscripter import nscripter_pages
from native_engines.visual_novel import detect_visual_novel, visual_novel_contract
from gdi_text_bridge import check_backend


class VisualNovelBridge(CapturedTextBridge):
    def __init__(self, session_id, source_path, receive, engine, prefetch_count=0):
        super().__init__(session_id, source_path, receive, prefetch_count)
        self.engine = engine
        self.engine_label = {"nscripter":"NScripter", "onscripter":"ONScripter", "yuris":"YU-RIS"}[engine]
        self.pages = None
        self.nscripter_pages = None
        self._yuris_current = None
        self.detach_deferred = False
        self._caption_lock = threading.Lock()
        self._caption = None

    def start(self, exe_path, **options):
        self.contract = visual_novel_contract(exe_path)
        if self.contract['engine'] != self.engine:
            raise ValueError("The selected player belongs to another text contract")
        self._yuris_current = None
        self.pages = onscripter_pages(exe_path, for_presentation=True) if self.engine=='onscripter' else None
        if self.pages:
            self.contract['script_pages'] = self.pages.runtime()
        if self.engine == 'nscripter' and self.contract.get('message_window'):
            self.nscripter_pages = nscripter_pages(exe_path)
            if self.nscripter_pages:
                self.contract['script_cursor'] = self.nscripter_pages.runtime()
                self.contract['prefetch_count'] = self.prefetch_count
        if self.engine == 'yuris' and self.contract.get('glyph_compositor', {}).get('story_vm'):
            self.contract['prefetch_count'] = self.prefetch_count
        return super().start(exe_path, **options)

    def _source(self):
        presentation = self.source_path.with_name('OnscripterPresentation.js').read_text('utf-8') + '\n' if self.pages else ''
        if self.contract.get('glyph_compositor'):
            presentation += self.source_path.with_name('YurisCapture.js').read_text('utf-8') + '\n'
            if self.contract['glyph_compositor'].get('message_image'):
                presentation += self.source_path.with_name('YurisPresentation.js').read_text('utf-8') + '\n'
        if self.contract.get('message_window'):
            presentation += self.source_path.with_name('NScripterPresentation.js').read_text('utf-8') + '\n'
        return ("globalThis.RENPYLENS_VISUAL_NOVEL=" + json.dumps(self.contract) + ";\n" +
                self.source_path.with_name('NativeTextStream.js').read_text('utf-8') + '\n' +
                self.source_path.with_name('NativeTextRuntime.js').read_text('utf-8') + '\n' +
                presentation + FridaBridge._source(self))

    def presentation(self, message):
        if self.pages and message.get('action') == 'apply':
            message = {**message, 'units': [
                {**unit, 'native_font': self.pages.presentation_font(unit.get('translation'),
                    unit.get('fallback_fonts', []))}
                for unit in message.get('units', [])]}
        elif self.engine in ('nscripter', 'yuris') and message.get('action') == 'apply':
            from native_engines.alice_presentation import page_mask

            units = []
            for unit in message.get('units', []):
                text = unit.get('translation')
                if self.engine == 'yuris' and unit.get('speaker_row') and isinstance(text, str):
                    # The persistent screen caption has two rows. The game
                    # owns the separately rendered speaker sprite.
                    _, _, text = text.partition('\n')
                units.append({**unit, 'native_mask': page_mask(text, unit.get('width'), unit.get('height'),
                    unit.get('size'), unit.get('fallback_fonts', []))})
            message = {**message, 'units': units}
        return super().presentation(message)

    def _before_detach(self):
        try:
            if self.engine == 'yuris':
                self._restore_caption()
            if self.pages and self._script:
                self._script.exports_sync.restorepresentation()
        finally:
            super()._before_detach()

    def _update_caption(self, payload):
        import win32gui

        hwnd = payload.get('hwnd')
        raw = payload.get('bytes')
        if not isinstance(hwnd, int) or not isinstance(raw, list) or not 0 < len(raw) < 240:
            return
        try:
            title = bytes(raw).decode('cp932')
        except (TypeError, ValueError):
            return
        kana = re.compile(r'[\u3040-\u30ff]')
        if not kana.search(title):
            return
        with self._caption_lock:
            try:
                if self._closed.is_set() or not self._owns_caption(hwnd):
                    return
                original = win32gui.GetWindowText(hwnd)
                if original and not kana.search(original):
                    # From the host, Windows writes the Unicode title without
                    # running it through the game's ANSI window procedure.
                    win32gui.SetWindowText(hwnd, title)
                    if win32gui.GetWindowText(hwnd) == title:
                        self._caption = hwnd, original, title
            except win32gui.error:
                pass  # The game can close while the caption event is queued.

    def _owns_caption(self, hwnd):
        import win32gui
        import win32process

        return (win32gui.IsWindow(hwnd) and
                not win32gui.GetParent(hwnd) and
                win32process.GetWindowThreadProcessId(hwnd)[1] == self.pid)

    def _restore_caption(self):
        import win32gui

        with self._caption_lock:
            if not self._caption:
                return
            hwnd, original, title = self._caption
            self._caption = None
            try:
                if self._owns_caption(hwnd) and win32gui.GetWindowText(hwnd) == title:
                    win32gui.SetWindowText(hwnd, original)
            except win32gui.error:
                pass

    def _detach_session(self):
        if not self.pages:
            return super()._detach_session()
        # The old SDL player can keep Frida's detach waiting for an idle
        # event loop after the tracked text and listeners have been restored.
        import frida
        cancellation = frida.Cancellable()
        deadline = threading.Timer(2, cancellation.cancel)
        deadline.daemon = True
        with cancellation:
            deadline.start()
            try:
                super()._detach_session()
            except frida.OperationCancelledError:
                self.detach_deferred = True
                logging.getLogger(__name__).warning('Physical ONScripter detach deferred while the native player is idle')
            finally:
                deadline.cancel()

    def _packet(self, payload):
        if payload.get('type') == 'yuris_caption' and self.engine == 'yuris':
            self._update_caption(payload)
            return None
        if payload.get('type') == 'yuris_route' and self.engine == 'yuris':
            current = self._yuris_current
            if (not current or current['history_position'].get('visit') != payload.get('visit') or
                    current['current_segment']['source'] != payload.get('source') or
                    not getattr(self, 'contract', {}).get('glyph_compositor', {}).get('story_vm')):
                return None
            script = payload['script']
            candidates = []
            for item in payload['next'][:self.prefetch_count]:
                try:
                    source = bytes(item['bytes']).decode('cp932')
                except UnicodeDecodeError:
                    break
                if (not source or len(source)>len(current['current_segment']['source'])
                        or any(not char.isprintable() or char in '\\"<>「」{}' or '\ue000' <= char <= '\uf8ff'
                               for char in source)):
                    break
                candidates.append({'source': source, 'screen_text': True,
                                   'location': {'resource': 'YSTB', 'script': script, 'position': item['position']}})
            if not candidates:
                return None
            self._sequence += 1
            return dict(type='prefetch', engine=self.engine, protocol_version=3, session_id=self.session_id,
                        graph_id=self.graph_id, event_seq=self._sequence, state_version=current['state_version'],
                        history_position=current['history_position'], node_id=current.get('node_id', ''),
                        what=current['current_segment']['source'], who=current['current_segment']['who'],
                        screen_text=True, verified_screen_prefetch=True, prefetch=candidates)
        if payload.get('type') == 'nscripter_page':
            pages = self.nscripter_pages
            position = payload.get('position')
            row = pages.pages.get(position) if pages and type(position) is int else None
            payload = dict(type='dialogue',text=payload['source'],visit=payload['visit'],
                           screen_text=True,typography=payload.get('typography'))
            if row and row['source'] == payload['text']:
                following = []
                for item in pages.successors(position,self.prefetch_count):
                    # The observed current line fit this fixed-width window.
                    # No spanning layout operation has been interpreted.
                    if len(item['source']) > len(row['source']):
                        break
                    following.append(item)
                payload.update(screen_route=True, location=pages.location(position), prefetch=following)
            packet = super()._packet(payload)
            if packet:
                self._presentation_page = payload['visit'], packet['state_version']
            return packet
        if payload.get('type')=='onscript_page':
            position = payload.get('position')
            page = self.pages.pages.get(position) if self.pages else None
            if not page or page['end']!=payload.get('end'):
                return None
            payload = dict(type='dialogue',text=page['source'],visit=payload['visit'],
                           node_id='onscript:' + str(position),
                           location=self.pages.location(position),prefetch=self.pages.successors(position,self.prefetch_count))
        if payload.get('type') == 'text_stream':
            streams, decoders = {}, {}
            families = []
            for chunk in payload.get('chunks', []):
                key = str(chunk['key'])
                streams.setdefault(key, [])
                if 'text' in chunk:
                    text = chunk['text']
                else:
                    encoding = chunk['encoding']
                    if encoding not in {'cp932', 'utf-8'}:
                        raise ValueError('Unsupported native text encoding')
                    decoder = decoders.setdefault((key, encoding), codecs.getincrementaldecoder(encoding)('strict'))
                    text = decoder.decode(bytes(chunk['bytes']), final=False)
                streams[key].append(text)
                families.append(chunk.get('font_family'))
            text = '\n'.join(''.join(parts) for parts in streams.values())
            # Input is only a visit boundary. No empty page is inferred from it.
            if not text:
                return None
            payload = dict(type='dialogue', text=text, speaker='', choices=[], screen_text=True,
                           visit=payload['visit'], typography=single_typeface(families,
                               'sdl_ttf' if self.engine == 'onscripter' else 'gdi'))
            if self.engine == 'yuris' and getattr(self,'contract',{}).get('glyph_compositor',{}).get('message_image'):
                packet=super()._packet(payload)
                if packet:
                    self._presentation_page=payload['visit'],packet['state_version']
                    self._yuris_current=packet
                return packet
        return super()._packet(payload)
