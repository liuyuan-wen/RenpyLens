"""A scoped batch client shared by bundled and external plugins."""
from dataclasses import asdict, replace
from copy import deepcopy
from typing import Callable
from .contracts import ServiceError
from .translation_types import BatchRequest, BatchResult, TranslationProgress
from .translation_quality import collapsed_batch_indices, validate_translation
from .names import checked_batch_name_updates
from .typography import checked_spans


class BatchClient:
    def __init__(self, service, provider_id, config, *, priority='background', purpose='plugin', quota=None, cancel=None):
        self.service, self.cancel, self.closed = service, cancel, False
        self._collect_name_translations = not config.get('keep_original_names', False)
        self._auto_collect_names = config.get('auto_collect_names', True) and purpose != 'ocr'
        self._entity_protocol=config.get('entity_protocol','legacy') if purpose!='ocr' else 'legacy'
        self.handle = service.call('open', {'provider_id':provider_id, 'config':deepcopy(config),
            'options':{'priority':priority, 'purpose':purpose, 'quota':quota}}, cancel=cancel)['client']
        self.last_timing, self.last_quota = {}, {}

    def translate_batch(self, request: BatchRequest, *, on_progress: Callable[[TranslationProgress], object] | None = None) -> BatchResult:
        if self._entity_protocol=='source-v1':
            request=replace(request,entity_protocol='source-v1',extract_names=True,collect_name_translations=True)
        elif not self._collect_name_translations:
            request = replace(request, collect_name_translations=False)
        if not self._auto_collect_names:
            request = replace(request, extract_names=False)
        payload = asdict(request)
        if request.histories is None:payload.pop('histories')
        if not request.history:
            payload.pop('history')
        if not request.extract_names:
            payload.pop('extract_names')
        if request.collect_name_translations or not request.extract_names:
            payload.pop('collect_name_translations')
        result = self.service.call('translate_batch', {'client':self.handle, 'request':payload},
            cancel=self.cancel, on_progress=(lambda event:on_progress(TranslationProgress(**event))) if on_progress else None)
        if len(result['translations']) != len(request.entries):
            raise ServiceError('INVALID_RESULT', 'Batch result length differs from the input')
        self.last_timing, self.last_quota = result['timing'], result['quota']
        error = result['error']
        error = ServiceError(error['code'], error['message'], error['details']) if error else None
        try:failures = {int(key):value for key,value in result['failures'].items()}
        except ValueError as error:
            raise ServiceError('INVALID_RESULT','Batch failure indices must be integers') from error
        pending = set(result['pending'])
        indices = set(range(len(request.entries)))
        if not set(failures).issubset(indices) or not pending.issubset(indices) or pending.intersection(failures):
            raise ServiceError('INVALID_RESULT', 'Batch result contains invalid or overlapping item states')
        values = []
        for index,entry in enumerate(request.entries):
            quality = validate_translation(entry.source, result['translations'][index])
            values.append(quality.text if quality.valid and index not in pending and index not in failures else '')
            if not quality.valid and index not in pending: failures.setdefault(index,'quality')
        for index in collapsed_batch_indices([entry.source for entry in request.entries], values):
            values[index] = ''
            failures.setdefault(index, 'quality')
        updates = checked_batch_name_updates(result.get('name_updates', ()), request,
                                       {i for i, value in enumerate(values) if value})
        styles = {int(index):checked_spans(values[int(index)],spans)
                  for index,spans in result.get('style_spans',{}).items()
                  if str(index).isdigit() and int(index) in indices and values[int(index)]}
        speakers = {index:speaker for index,value in enumerate(values) if value
                    and request.entries[index].character.get('speaker')
                    and (speaker := result.get('speaker_translations',{}).get(str(index)))}
        return BatchResult(values, failures, pending, error, updates, styles, speakers)

    def close(self):
        if self.closed: return
        self.closed = True
        try: self.service.call('close', {'client':self.handle})
        except ServiceError as error:
            if error.code not in {'PLUGIN_STOPPED','SERVICE_UNAVAILABLE','RESOURCE_EXPIRED'}: raise

    def __enter__(self): return self
    def __exit__(self, *_): self.close()
