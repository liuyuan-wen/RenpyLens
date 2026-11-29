"""Optional diagnostic sink; the runtime never imports application logging."""
import logging


class Diagnostics:
    def __init__(self):
        self.sink = None
        self.listeners = set()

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
        if self.sink:
            self.sink.register_secrets(*args, **kwargs)

    def redact(self, text):
        return self.sink.redact(text) if self.sink else text


diagnostics = Diagnostics()
