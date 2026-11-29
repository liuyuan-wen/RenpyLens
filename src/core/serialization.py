"""Convert domain values to the public JSON representation."""
from dataclasses import asdict,is_dataclass
from pathlib import Path


def public_value(item):
    if isinstance(item,Path): return str(item)
    if is_dataclass(item): return public_value(asdict(item))
    if isinstance(item,dict): return {key:public_value(value) for key,value in item.items() if not key.startswith('_')}
    if isinstance(item,(list,set,tuple)): return [public_value(value) for value in item]
    return item
