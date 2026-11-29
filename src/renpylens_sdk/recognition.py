"""Workflow adapter for the public OCR contract; no local provider fallback."""
import base64
from typing import Callable, Literal, overload
from .ocr import OcrBlock, OcrError
from renpylens_sdk.contracts import ServiceError
from .client import Cancellation


class RecognitionClient:
    def __init__(self, recognition, resources):
        self.recognition, self.resources = recognition, resources

    @overload
    def recognize(self, png: bytes, settings: dict, cancel: Cancellation | None = None, progress: Callable = ..., *, details: Literal[False] = False) -> list[OcrBlock]: ...
    @overload
    def recognize(self, png: bytes, settings: dict, cancel: Cancellation | None = None, progress: Callable = ..., *, details: Literal[True]) -> tuple[list[OcrBlock], list[OcrBlock]]: ...
    def recognize(self, png, settings, cancel=None, progress=lambda *_:None, *, details=False):
        resource = self.resources.call('create', {'service':'ocr.recognition',
            'data':base64.b64encode(png).decode('ascii')})['handle']
        try:
            result = self.recognition.call('recognize', {'image':resource, 'settings':settings}, cancel=cancel,
                                           on_progress=lambda event:progress(*event['values']))
            raw = [OcrBlock(**row) for row in result['raw']]
            blocks = [OcrBlock(**row) for row in result['blocks']]
            return (raw, blocks) if details else blocks
        except ServiceError as error:
            if error.code == 'CANCELLED':
                raise InterruptedError() from error
            if error.code == 'OCR_ERROR':
                raise OcrError(str(error), **(error.details or {})) from error
            raise
        finally:
            self.resources.call('release', {'handle':resource})

    def list_models(self, settings):
        return self.recognition.call('models', {'settings':settings})
