"""Portable domain snapshot integrity, shared by source and native SDK consumers."""
import hashlib
import json


def snapshot_digest(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8'))
        digest.update(b'\n')
    return digest.hexdigest()
