"""CatSystem FES data and the small, deterministic part of its route language.

FES also describes animation, audio and system menus. Only actions reached from
an actual choice button are considered narrative branches; unknown calls stop
prediction instead of executing the engine's scripts.
"""
import re
import struct
import zlib

from .scripts import decode_script


def parse_fes(data):
    if len(data) < 16 or data[:4] != b'FES\0':
        raise ValueError('Invalid FES header')
    packed, unpacked = struct.unpack_from('<II', data, 4)
    if packed != len(data)-16:
        raise ValueError('Truncated FES resource')
    try:
        plain = zlib.decompress(data[16:])
    except zlib.error as exc:
        raise ValueError('Invalid FES compression') from exc
    if len(plain) != unpacked:
        raise ValueError('Invalid FES size')
    return FesScript(decode_script(plain))


class FesScript:
    def __init__(self, source):
        self.macros, self.labels = {}, {}
        self.subcommands = []
        section, lines = '', None
        for raw in source.splitlines():
            line = re.sub(r'"(?:\\.|[^"\\])*"|//.*',
                          lambda m: '' if m[0].startswith('//') else m[0],raw).strip()
            if not line: continue
            if line.startswith('#'):
                section = line[1:]
                lines = self.labels.setdefault(section,[]) if ' ' not in section else None
            elif section == 'MACRO':
                key,_,value = line.partition(' ')
                try: self.macros[key] = int(value.strip(),0)
                except ValueError: pass
            elif section == 'SUBCOMMAND':
                fields=line.split()
                if len(fields)>=3:
                    self.subcommands.append(fields)
            elif lines is not None:
                lines.append(line)
        refs=re.findall(r'\\(\w+)',source)
        self.local_ids=sorted({int(r if r.isdigit() else self.macros[r]) for r in refs
                               if r.isdigit() or r in self.macros
                               if str(r if r.isdigit() else self.macros[r]).isdigit()})
        refs=re.findall(r'\$(\w+)',source)
        self.global_ids=sorted({int(r if r.isdigit() else self.macros[r]) for r in refs
                                if r.isdigit() or r in self.macros
                                if str(r if r.isdigit() else self.macros[r]).isdigit()})

    def snapshot(self):
        return dict(macros=self.macros, labels=self.labels, subcommands=self.subcommands)

    def branch(self, button, index, variables, local_variables=None, *, policy=None):
        from renpylens_sdk.fes import FesAnalysis
        return FesAnalysis(self.snapshot()).branch(button, index, variables, local_variables)
