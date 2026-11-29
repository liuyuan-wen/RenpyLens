"""Bundled OCR provider. Recognition has no dependency on a desktop workflow."""
import base64
import threading

from ocr.models import ModelStore
from ocr.providers import Recognizer
from ocr import OcrError
from i18n import tr
from renpylens_sdk.contracts import call_cancelled, call_progress, ServiceError


def activate(context, host):
    resources = context.require('kernel.resources')
    recognizer = Recognizer(ModelStore())
    context.defer(recognizer.close)

    def recognize(params):
        png = base64.b64decode(resources.call('read', {'handle':params['image']})['data'], validate=True)
        progress = call_progress.get()
        try:
            raw, blocks = recognizer.recognize(png, params['settings'], call_cancelled.get() or threading.Event(),
                lambda *args: progress({'values':list(args)}) if progress else None, details=True)
        except OcrError as error:
            raise ServiceError('OCR_ERROR',str(error), details={
                'pause':error.pause, 'retry_after':error.retry_after}) from error
        except ImportError as error:
            raise ServiceError('OCR_ERROR',str(tr('ocr.runtime_unavailable', module=error.name or 'OCR')),
                               details={'pause':True,'retry_after':0}) from error
        except InterruptedError as error:
            raise ServiceError('CANCELLED','OCR cancelled') from error
        return {'raw':[block.payload() for block in raw], 'blocks':[block.payload() for block in blocks]}

    context.provide('ocr.recognition', {'recognize':recognize,
        'models':lambda params:recognizer.list_models(params['settings'])})
