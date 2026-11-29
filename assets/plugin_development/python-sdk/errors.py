"""Portable HTTP failures shared by source and executable plugin callers."""
from .contracts import ServiceError


def http_error(error):
    import httpx
    if isinstance(error,httpx.HTTPStatusError):
        status=error.response.status_code
        code='rate_limit' if status==429 else 'transient' if status in (408,504) or status>=500 else 'permanent'
        details={'status':status,'pause':status in (401,403)}
        retry=error.response.headers.get('Retry-After','')
        try:details['retry_after']=max(0,float(retry))
        except ValueError:
            if retry:
                from datetime import datetime,timezone
                from email.utils import parsedate_to_datetime
                try:details['retry_after']=max(0,(parsedate_to_datetime(retry)-datetime.now(timezone.utc)).total_seconds())
                except (ValueError,TypeError,OverflowError):pass
        return ServiceError(code,f'HTTP {status}',details)
    if isinstance(error,(httpx.RequestError,TimeoutError,ConnectionError)):
        return ServiceError('transient',type(error).__name__,{})
    return None
