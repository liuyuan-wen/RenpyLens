"""Chinese word boundaries for Qt's otherwise unsegmented Han selections."""
from functools import lru_cache
import re

from jieba import Tokenizer
from threading import Thread


_HAN = re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U000323af]')
_tokenizer = Tokenizer()


def warm_word_selection():
    # Tokenizer.initialize serializes concurrent calls, including a first
    # selection during startup. Keep dictionary I/O off the Qt event thread.
    Thread(target=_tokenizer.initialize, name='caption-segmentation', daemon=True).start()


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
