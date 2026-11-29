"""Public OCR values and service client."""
from dataclasses import asdict, dataclass

@dataclass
class OcrBlock:
    id: str
    source: str
    polygon: list[list[float]]
    order: int = 0
    confidence: float | None = None
    translation: str = ''

    @property
    def rect(self):
        xs, ys = zip(*self.polygon)
        return min(xs), min(ys), max(xs), max(ys)

    def payload(self):
        return {key:value for key,value in asdict(self).items() if value is not None}


class OcrError(RuntimeError):
    def __init__(self, message, *, pause=False, retry_after=0):
        super().__init__(message)
        self.pause, self.retry_after = pause, retry_after


