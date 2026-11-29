"""Bound encoded JSON string fragments without truncating Unicode text."""
import json


def text_chunk(text, offset, max_bytes):
    end = min(len(text), offset + max_bytes)
    low, high = offset, end
    while low < high:
        middle = (low + high + 1) // 2
        if len(json.dumps(text[offset:middle], ensure_ascii=False).encode('utf-8')) <= max_bytes:
            low = middle
        else:
            high = middle - 1
    return text[offset:low], low
