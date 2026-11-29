"""Chinese word boundaries for Qt's otherwise unsegmented Han selections."""
from functools import lru_cache
import re
from threading import Thread

from jieba import Tokenizer


_HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]')
_tokenizer = Tokenizer()
_warmup_thread = None


def prepare_word_selection(text):
    """Load the dictionary off the UI thread when Chinese first appears."""
    global _warmup_thread
    if _warmup_thread is None and _HAN.search(text):
        _warmup_thread = Thread(target=_tokenizer.initialize, daemon=True)
        _warmup_thread.start()


@lru_cache(maxsize=128)
def _word_spans(text):
    position = 0
    spans = []
    for word in _tokenizer.cut(text):
        end = position + len(word.encode('utf-16-le')) // 2
        spans.append((position, end))
        position = end
    return spans


def chinese_word_span(text, position, native_selection):
    """Refine selections containing Han, returning Qt UTF-16 word bounds."""
    if not _HAN.search(native_selection):
        return None
    return next((start, end) for start, end in _word_spans(text)
                if start <= position < end)
