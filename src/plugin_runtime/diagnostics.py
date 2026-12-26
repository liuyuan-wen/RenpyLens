"""Optional diagnostic sink; the runtime never imports application logging."""
import json
import logging
import re


class Diagnostics:
    def __init__(self):
        self.sink = None
        self.listeners = set()
        self.secrets = set()

    def subscribe(self, listener):
        self.listeners.add(listener)
        return lambda:self.listeners.discard(listener)

    def context_fields(self):
        return self.sink.context_fields() if self.sink else {}

    def emit(self, module, event, **values):
        self.notify({'module':module,'event':event,**values})
        if self.sink:
            self.sink.emit(module, event, **values)
        else:
            logging.getLogger('renpylens.plugins').debug('%s %s', module, event)

    def exception(self, module, event, error, **values):
        import traceback
        self.notify({'module':module,'event':event,'message':str(error),
            'traceback':''.join(traceback.format_exception(error)),**values})
        if self.sink:
            self.sink.exception(module, event, error, **values)
        else:
            logging.getLogger('renpylens.plugins').debug('%s: %s', event, type(error).__name__)

    def notify(self, event):
        for listener in tuple(self.listeners):
            try:listener(event)
            except Exception:
                logging.getLogger('renpylens.plugins').debug('Diagnostic listener failed',exc_info=True)

    def register_secrets(self, *args, **kwargs):
        def collect(value, sensitive=False):
            if isinstance(value, dict):
                for key, item in value.items():
                    collect(item, sensitive or bool(re.search(r'(?i)token|password|secret|api.?key|authorization', key)))
            elif isinstance(value, (list, tuple)):
                for item in value: collect(item, sensitive)
            elif sensitive and isinstance(value, str) and value:
                self.secrets.add(value)
        for value in args: collect(value, kwargs.get('sensitive', False))
        if self.sink:
            self.sink.register_secrets(*args, **kwargs)

    def redact(self, text):
        try:
            value = json.loads(text)
        except (ValueError, TypeError):
            pass
        else:
            def clean(item):
                if isinstance(item, dict):
                    return {key: '[redacted]' if re.search(r'(?i)token|password|secret|api.?key|authorization|cookie', key)
                            else clean(value) for key, value in item.items()}
                if isinstance(item, list): return [clean(value) for value in item]
                if isinstance(item, str): return self.redact(item)
                return item
            if isinstance(value, (dict, list)):
                return json.dumps(clean(value), ensure_ascii=False)
        text = self.sink.redact(text) if self.sink else str(text)
        for secret in sorted(self.secrets, key=len, reverse=True):
            text = text.replace(secret, '[redacted]')
        text = re.sub(r'(https?://)[^/\s@]+@', r'\1[redacted]@', text)
        text = re.sub(r'(?i)((?:authorization|cookie|api[_-]?key|password|secret|token)[\"\s]*[:=]\s*)(?:Bearer\s+)?[^\r\n,;}]+', r'\1[redacted]', text)
        return text


diagnostics = Diagnostics()
