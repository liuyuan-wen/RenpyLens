"""Session-only OCR test data; pixels never enter events or persistent storage."""
import base64
from copy import deepcopy
from io import BytesIO
import threading
import time
import uuid
from concurrent.futures import CancelledError
from ocr.pipeline import read_image, prepare_image, comparison_pixels
from translator import create_translator
from request_policy import RequestOptions
from core import logging as journal
from ocr import OcrError
from i18n import tr


from renpylens_sdk.translation_types import BatchRequest
from config import AUTO_SOURCE_LANGUAGE


def thumbnail(image):
    image = image.copy()
    image.thumbnail((1600,1200))
    data = BytesIO()
    image.save(data, 'JPEG', quality=85)
    return 'data:image/jpeg;base64,'+base64.b64encode(data.getvalue()).decode()


class OcrPreview:
    def __init__(self, service):
        self.service = service
        self.cancel = threading.Event()
        self.image = None
        self.id = ''
        self.state = {}
        self.capturing = False
        self.image_revision = 0
        self.input_generation = 0
        self.processed_options = None
        self.clear()

    def clear(self):
        with self.service.lock:
            self.input_generation += 1
            if self.capturing: self._finish_capture()
            self.capturing = False
            self.compared_image = None
            self.previous_text = []
            self.cancel.set()
            self.cancel = threading.Event()
            self.id = uuid.uuid4().hex
            self.image = None
            self.processed_options = None
            self.image_revision += 1
            self.state = {'id':self.id,'image_revision':self.image_revision,'stale':False,'capturing':False,'busy':False,'stage':'idle','error':'','raw':[],
                          'blocks':[],'original':'','processed':'','width':0,'height':0,
                          'elapsed_ms':0,'image_difference':None,'text_similarity':None}
            return self.snapshot()

    def snapshot(self, include_images=True):
        with self.service.lock:
            result = deepcopy(self.state)
            result['capturing'] = self.capturing
            if not include_images:
                result.update(original='',processed='')
            return result

    def _finish_capture(self, *, restore_window=True):
        self.capturing = False
        self.service.restore_capture()
        self.service.host_call('ocr.capture.finish',{'restore':restore_window,'end':self.service.session is None})

    def cancel_capture(self, *, restore_window=True):
        with self.service.lock:
            self._finish_capture(restore_window=restore_window)
            self.id = uuid.uuid4().hex
            self.state['id'] = self.id
            self.state['stage'] = 'ready' if self.image else 'idle'
            return self.service.emit()

    def invalidate(self):
        with self.service.lock:
            self.stop()
            self.state.update(stale=bool(self.image),raw=[],blocks=[],error='')
            self.state['stage'] = 'ready' if self.image else 'idle'

    def invalidate_translation(self):
        with self.service.lock:
            self.stop()
            for block in self.state['blocks']:
                block['translation'] = ''
            self.state['error'] = ''
            self.state['stage'] = 'ready' if self.image else 'idle'

    def input(self, source):
        service = self.service
        ticket = self.input_generation
        data = None
        if source == 'file':
            selected = service.host_call('ui.choose_file', {'title':'OCR','save':False})
            if not selected: return self.snapshot()
            with open(selected,'rb') as stream: data = stream.read(20*1024*1024+1)
            if len(data) > 20*1024*1024: raise ValueError('OCR image exceeds transport limit')
            read_image(data)  # Invalid files must not interrupt the live session.
        with service.lock:
            if ticket != self.input_generation: return self.snapshot()
            previous_image, previous_text = self.compared_image, self.state['blocks']
            self.clear()
            self.compared_image, self.previous_text = previous_image, previous_text
            if service.session: service.control('pause',reason='preview')
            if source == 'capture':
                self.capturing = True
                self.state['stage'] = 'selecting'
                service.overlay.ensure()
                exclusions = service.host_call('ocr.capture.begin',{})
                service.notify('ocr.start', {'session_id':self.id,'preview_id':self.id,
                                'automatic':False,'display':'pane','interval_ms':1000,
                                'exclude_windows':exclusions if isinstance(exclusions,list) else []})
            else:
                self.receive(self.id,data)
            return self.snapshot()

    def receive(self, ticket, data):
        if len(data) > 20*1024*1024: raise ValueError('OCR image exceeds transport limit')
        image = read_image(data)
        original = thumbnail(image)
        with self.service.lock:
            if ticket != self.id: return
            capturing = self.capturing
            self.image = data
            self.state.update(original=original,width=image.width,height=image.height,stage='ready',stale=True)
            if capturing: self._finish_capture()
        self.process()

    def process(self):
        with self.service.lock:
            data, ticket = self.image, self.id
            options = deepcopy(self.service.config['ocr']['image'])
            if data and options != self.processed_options:
                self.invalidate()
        if data:
            image, _ = prepare_image(read_image(data),options)
            processed = thumbnail(image)
            with self.service.lock:
                if ticket == self.id and options == self.service.config['ocr']['image']:
                    if self.state['processed'] != processed:
                        self.image_revision += 1
                    self.state.update(processed=processed,image_revision=self.image_revision)
                    self.processed_options = options
        with self.service.lock:
            return self.snapshot()

    def run(self, translate=False):
        service = self.service
        with service.lock:
            if not self.image or self.state['busy'] or (translate and self.state['stale']): return self.snapshot()
            self.cancel.set()
            self.cancel = cancel = threading.Event()
            ticket, data = self.id, self.image
            if service.session: service.control('pause')
            config = deepcopy(service.config)
            settings = service.recognition_settings()
            previous = deepcopy(self.state)
            self.state.update(busy=True,stage='translation' if translate else 'recognition',error='')
        def work():
            started = time.monotonic()
            try:
                outcome = None
                if cancel.is_set(): raise InterruptedError()
                if translate:
                    from ocr import OcrBlock
                    raw = previous['raw']
                    blocks = [OcrBlock(**b) for b in previous['blocks']]
                    if not blocks: return
                    if service.quota_blocked():
                        from core.builtin_access import require_daily_quota
                        require_daily_quota(service.daily_quota)
                    options = RequestOptions(batch_service=service.batch_service, plugin_registry=service.plugin_registry, admission=service.admission,
                                             cancel_event=cancel, purpose="ocr")
                    client = create_translator(config["translation_engine"], config, options=options)
                    try:
                        outcome = client.translate_batch(BatchRequest.from_texts([b.source for b in blocks], source_lang=AUTO_SOURCE_LANGUAGE, target_lang=config['target_lang'], game_title=''))
                        for i,(b,value) in enumerate(zip(blocks,outcome.translations)):
                            if value and i not in outcome.failures and i not in outcome.pending:b.translation=value
                    finally: client.close()
                else:
                    service.wait_backoff(cancel)
                    raw_blocks, blocks = service.recognizer.recognize(data,settings,cancel,service.recognition_progress,details=True)
                    raw = [b.payload() for b in raw_blocks]
                image = comparison_pixels(read_image(data))
                with service.lock:
                    if ticket == self.id and not cancel.is_set():
                        from difflib import SequenceMatcher
                        from ocr.pipeline import image_difference
                        old_image = getattr(self,'compared_image',None)
                        old_text = '\n'.join(b['source'] for b in (previous['blocks'] or getattr(self,'previous_text',[])))
                        text = '\n'.join(b.source for b in blocks)
                        self.state.update(raw=raw,blocks=[b.payload() for b in blocks],stage='ready',stale=False,
                            elapsed_ms=round((time.monotonic()-started)*1000),
                            image_difference=image_difference(old_image,image) if old_image else None,
                            text_similarity=SequenceMatcher(None,old_text,text).ratio()*100 if old_text else None)
                        self.compared_image = image
                        if outcome is not None and outcome.error is not None:
                            raise outcome.error
                        if outcome is not None and any(not b.translation for b in blocks):
                            raise OcrError(next(iter(outcome.failures.values()),str(tr('ocr.translation_incomplete'))))
            except (InterruptedError, CancelledError): pass
            except Exception as error:
                with service.lock:
                    if ticket == self.id and not cancel.is_set():
                        service.record_backoff(error)
                        journal.exception('translation','ocr.failed',error,provider=settings['provider'],stage='test_translation' if translate else 'test_recognition')
                        self.state.update(error=str(error),stage='error')
            finally:
                with service.lock:
                    service.model_state['recognition_download'] = False
                    if ticket == self.id and self.cancel is cancel: self.state['busy'] = False
        service.pool.submit(work)
        return self.snapshot()

    def stop(self, *, restore_window=True):
        with self.service.lock:
            self.input_generation += 1
            if self.capturing: self.cancel_capture(restore_window=restore_window)
            self.cancel.set()
            if self.state['busy']:
                self.state['busy'] = False
                self.state['stage'] = 'ready' if self.state['blocks'] else 'idle'
            return self.snapshot()
