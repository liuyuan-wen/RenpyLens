"""Content-free exception locations shared by hosts and isolated workers."""
from pathlib import Path
import traceback


def exception_details(error):
    """Do not copy exception messages, source lines, or local variables."""
    seen = set()
    def describe(value):
        if id(value) in seen:
            return None
        seen.add(id(value))
        if getattr(value,'_journal_error_id',None):
            return {'error_type':type(value).__name__,'error_id':value._journal_error_id}
        frames = traceback.extract_tb(value.__traceback__)
        if isinstance(value, SyntaxError):
            frames.append(traceback.FrameSummary(value.filename or '', value.lineno or 0, '<module>'))
        result = {'error_type': type(value).__name__, 'locations': [
            {'file': Path(frame.filename).name, 'line': frame.lineno, 'function': frame.name}
            for frame in frames[-32:]]}
        if isinstance(value, ImportError) and value.name:
            result['missing_module'] = value.name
        code = getattr(value, 'code', None)
        if isinstance(code, str): result['error_code'] = code
        for name in ('errno', 'winerror', 'status_code'):
            number = getattr(value, name, None)
            if isinstance(number, int): result[name] = number
        response = getattr(value, 'response', None)
        if response is not None and isinstance(getattr(response, 'status_code', None), int):
            result['status_code'] = response.status_code
        cause = value.__cause__ or (None if value.__suppress_context__ else value.__context__)
        if cause is not None and len(seen) < 8:
            result['cause'] = describe(cause)
        if isinstance(value, BaseExceptionGroup):
            result['errors'] = [describe(child) for child in value.exceptions[:8]]
        return result
    return describe(error)
