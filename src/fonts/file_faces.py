"""Font file inspection for the desktop overlay's non-Qt worker."""
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from functools import lru_cache
from io import BytesIO
from multiprocessing import get_context
from pathlib import Path
from threading import Lock

from fonts.store import FontStore
from renpylens_semantics.font_coverage import needs_sequence_check, requires_glyph


@lru_cache(maxsize=8)
def read_face(signature):
    path, _, face = signature
    data = Path(path).read_bytes()
    if face or data[:4] == b'ttcf':
        from fontTools.ttLib import TTFont
        with TTFont(BytesIO(data), fontNumber=face) as source:
            output = BytesIO()
            source.save(output)
            data = output.getvalue()
    return data


@lru_cache(maxsize=32)
def file_coverage(signature):
    from fontTools.ttLib import TTFont
    from fontTools.pens.boundsPen import ControlBoundsPen
    font = TTFont(BytesIO(Path(signature[0]).read_bytes()), fontNumber=signature[2], lazy=True)
    cmap = font.getBestCmap() or {}
    outlines = font.getGlyphSet() if ('glyf' in font or 'CFF ' in font or 'CFF2' in font) else None
    bitmap = any(tag in font for tag in ('CBDT', 'sbix', 'EBDT', 'COLR', 'SVG '))
    lock, known = Lock(), {}

    def visible(point):
        if point not in known:
            name = cmap.get(point)
            covered = bool(name and name != '.notdef')
            if covered and outlines is not None and not bitmap:
                pen = ControlBoundsPen(outlines)
                outlines[name].draw(pen)
                covered = pen.bounds is not None
            known[point] = covered
        return known[point]

    def covers(fragment):
        with lock:
            if needs_sequence_check(fragment):
                from fonts.presentation import file_sequence_coverage
                return file_sequence_coverage(signature[0], signature[2], fragment, visible)['covered']
            return all(not requires_glyph(c) or visible(ord(c)) for c in fragment)

    return covers


def path_signature(path, face=0):
    if path is not None and path.is_file():
        return str(path), path.stat().st_mtime_ns, face


@lru_cache(maxsize=128)
def installed_signature(family, style):
    from fonts.presentation import system_fonts
    for row in system_fonts(family, style):
        return path_signature(Path(row['path']), row['face'])


def system_signature(store, family, style, registered):
    if family.startswith(('system-face:', 'import:', 'RL Local ')):
        from fonts.presentation import system_fonts
        rows = system_fonts(family, style, store=store)
        if rows:
            row = rows[0]
            path = Path(row['path'])
            if family.startswith('system-face:'):
                stat = path.stat()
                path = store.renderer_face(path, row['face'], stat.st_size, stat.st_mtime_ns, private=True)
            return path_signature(path)
        return None
    signature = registered.get((family, style))
    if signature and path_signature(Path(signature[0]), signature[2]) == signature:
        return signature
    if family.startswith(('RenpyLens ', 'RL Face ')):
        return None
    signature = installed_signature(family, style)
    if signature and path_signature(Path(signature[0]), signature[2]) != signature:
        installed_signature.cache_clear()
        return installed_signature(family, style)
    return signature


def _material(store, row, game, default_family, registered, use_qt):
    kind = row['kind']
    if kind == 'source':
        signature = path_signature(store.source_path(store.source(game, {'id':row['id']})))
    elif kind == 'asset':
        signature = path_signature(store.prepared_path(row['id'], row['weight']))
    elif kind in ('default', 'system'):
        family, style = row.get('family') or default_family, row.get('style', '')
        signature = system_signature(store, family, style, registered)
        if signature is None or use_qt or kind == 'default':
            return (signature, None) if signature else None
        if not family.startswith(('system-face:', 'import:', 'RL Local ')):
            from fonts.presentation import _metadata
            path, modified, face = signature
            path = Path(path)
            if style and style.casefold() not in _metadata(path)[face]['styles']:
                return None
            path = store.renderer_face(path, face, path.stat().st_size, modified, private=True)
            signature = path_signature(path)
    else:
        raise ValueError('Unknown font descriptor')
    return (signature, read_face(signature)) if signature else None


def prepare_materials(store, rows, game, default_family, registered, qt_faces):
    return [_material(store, row, game, default_family, registered, use_qt)
            for row, use_qt in zip(rows, qt_faces)]


def covered_fragments(materials, fragments):
    checks = [file_coverage(signature) if signature else None for signature in materials]
    return [[check is not None and check(fragment) for check in checks] for fragment in fragments]


def clear_caches():
    from fonts.presentation import refresh_directory
    refresh_directory()
    for function in (installed_signature, file_coverage, read_face):
        function.cache_clear()


@lru_cache(maxsize=1)
def _store(root):
    return FontStore(root)


def _prepare(root, *args):
    return prepare_materials(_store(root), *args)


def _directory(root, locale):
    from fonts.presentation import directory_aliases
    return directory_aliases(_store(root), locale)


class FaceProcess:
    """Bounded font parsing. Retire the exact failed pool, including queued work."""
    def __init__(self, timeout=8):
        self.timeout = timeout
        self.lock = Lock()
        self.pool = None
        self.closed = False

    def _retire(self, pool):
        with self.lock:
            if self.pool is not pool or pool is None:
                return
            self.pool = None
            # Python 3.12 has no public terminate_workers(). Take a snapshot
            # before shutdown drops its process handles.
            workers = tuple((pool._processes or {}).values())
            pool.shutdown(wait=False, cancel_futures=True)
        for worker in workers:
            if worker.is_alive():
                worker.terminate()
            worker.join(timeout=.5)
            if worker.is_alive():
                worker.kill()
                worker.join(timeout=.5)

    def _call(self, function, *args):
        with self.lock:
            if self.closed:
                raise RuntimeError('Font worker closed')
            if self.pool is None:
                self.pool = ProcessPoolExecutor(max_workers=1, mp_context=get_context('spawn'))
            pool = self.pool
        try:
            return pool.submit(function, *args).result(timeout=self.timeout)
        except (BrokenProcessPool, TimeoutError):
            self._retire(pool)
            raise

    def prepare(self, root, *args):
        return self._call(_prepare, root, *args)

    def coverage(self, signatures, fragments):
        return self._call(covered_fragments, signatures, fragments)

    def directory(self, root, locale):
        return self._call(_directory, root, locale)

    def invalidate(self):
        self._retire(self.pool)

    def close(self):
        with self.lock:
            self.closed = True
        self._retire(self.pool)
