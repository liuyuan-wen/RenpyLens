"""Versioned, verified, cancellable model downloads owned by the host."""
import hashlib
import os
from pathlib import Path
import threading
from weakref import WeakValueDictionary
import httpx
from application_paths import application_data_dir


MODEL_VERSION = 'PP-OCRv6-small-v3.10.0'
MODELS = {
    'det': ('PP-OCRv6_det_small.onnx', '090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f'),
    'rec': ('PP-OCRv6_rec_small.onnx', '6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884'),
}


_locks = WeakValueDictionary()
_locks_guard = threading.Lock()


class ModelStore:
    def __init__(self, root=None):
        self.root = Path(root or Path(application_data_dir())/'ocr'/'models'/MODEL_VERSION)
        with _locks_guard:
            key = str(self.root.resolve()).casefold()
            self._lock = _locks.setdefault(key,threading.Lock())
        self._verified = {}
        self._verification_lock = threading.RLock()

    def path(self, kind):
        return self.root / MODELS[kind][0]

    def verify(self, kinds):
        with self._verification_lock:
            self._verified.clear()
            return {kind:self.ready(kind) for kind in kinds}

    def status(self, kind):
        """Cached readiness; None means verification belongs on a worker."""
        path = self.path(kind)
        try:
            stat = path.stat()
        except OSError:
            return False
        return self._verified.get((kind, stat.st_size, stat.st_mtime_ns))

    def ready(self, kind):
        with self._verification_lock:
            cached = self.status(kind)
            if cached is not None:
                return cached
            path = self.path(kind)
            try:
                stat = path.stat()
            except OSError:
                return False
            signature = (kind, stat.st_size, stat.st_mtime_ns)
            try:
                valid = self._digest(path) == MODELS[kind][1]
            except OSError:
                valid = False
            self._verified = {key:value for key,value in self._verified.items() if key[0] != kind}
            self._verified[signature] = valid
            return valid

    @staticmethod
    def _digest(path):
        digest = hashlib.sha256()
        with path.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                digest.update(chunk)
        return digest.hexdigest()

    def ensure(self, kinds, cancel, progress=lambda *_: None):
        while not self._lock.acquire(timeout=.1):
            if cancel.is_set(): raise InterruptedError()
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            for kind in kinds:
                if cancel.is_set():
                    raise InterruptedError()
                if self.ready(kind):
                    continue
                filename, expected = MODELS[kind]
                url = f'https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv6/{kind}/{filename}'
                path = self.path(kind)
                partial = path.with_suffix('.part')
                try:
                    digest, done = hashlib.sha256(), 0
                    with httpx.stream('GET', url, follow_redirects=True, timeout=60) as response:
                        response.raise_for_status()
                        total = int(response.headers.get('content-length', 0))
                        progress(kind, 0, total)
                        with partial.open('wb') as stream:
                            for chunk in response.iter_bytes(256*1024):
                                if cancel.is_set():
                                    raise InterruptedError()
                                stream.write(chunk)
                                digest.update(chunk)
                                done += len(chunk)
                                progress(kind, done, total)
                    if digest.hexdigest() != expected:
                        raise ValueError('OCR model checksum mismatch: ' + filename)
                    os.replace(partial, path)
                    self.ready(kind)
                finally:
                    partial.unlink(missing_ok=True)
        finally:
            self._lock.release()
        return {kind: str(self.path(kind)) for kind in kinds}
