"""AVM1 bytecode for polling displayed Flash text over a local XMLSocket."""

from __future__ import annotations

import json
import struct


def action(code, data=b""):
    return bytes([code]) + (struct.pack("<H", len(data)) + data if code >= 128 else b"")


def push(value):
    if value is None:
        data = b"\x02"
    elif isinstance(value, bool):
        data = b"\x05" + bytes([value])
    elif isinstance(value, int):
        data = b"\x07" + struct.pack("<i", value)
    else:
        data = b"\x00" + value.encode("utf-8") + b"\0"
    return action(0x96, data)


def var(name):
    return push(name) + action(0x1C)


def member(obj, name):
    return obj + push(name) + action(0x4E)


def call(obj, name, *args):
    return b"".join(reversed(args)) + push(len(args)) + obj + push(name) + action(0x52)


def global_call(name, *args):
    return b"".join(reversed(args)) + push(len(args)) + push(name) + action(0x3D)


def local(name, value):
    return push(name) + value + action(0x3C)


def set_member(obj, name, value):
    return obj + push(name) + value + action(0x4F)


CONTROL_LABEL_MARKER = set_member(var("this"), "__renpylens_control_label", push(True)) + b"\0"
_PROBE_GUARD = member(var("_root"), "__renpylens_socket")


def is_probe_action(payload):
    """The injected setup guard jumps across its entire private action tag."""
    prefix = _PROBE_GUARD + b"\x9d\x02\x00"
    offset = len(prefix)
    return (len(payload) > offset + 2 and payload.startswith(prefix) and payload[-1] == 0
            and struct.unpack_from("<h", payload, offset)[0] == len(payload) - offset - 3)


def snapshot_text_marker(depth):
    # Timeline depths occupy the negative half of AVM1's depth range.
    field = call(var("this"), "getInstanceAtDepth", push(depth - 16384))
    return set_member(field, "__renpylens_snapshot_text", push(True))


_SNAPSHOT_MARKER = snapshot_text_marker(0)


def is_display_marker_action(payload):
    if not payload.endswith(b"\0"):
        return False
    markers = payload[:-1].removeprefix(CONTROL_LABEL_MARKER[:-1])
    size = len(_SNAPSHOT_MARKER)
    while markers:
        marker = markers[:size]
        # The first ActionPush has an integer depth at bytes 4–7.
        if marker[:4] != _SNAPSHOT_MARKER[:4] or marker[8:] != _SNAPSHOT_MARKER[8:]:
            return False
        markers = markers[size:]
    return True


def join(*parts):
    return parts[0] + b"".join(part + action(0x21) for part in parts[1:])


class Code:
    def __init__(self):
        self.data = bytearray()
        self.labels = {}
        self.fixups = []

    def add(self, data):
        self.data.extend(data)

    def label(self, name):
        self.labels[name] = len(self.data)

    def jump(self, name, condition=None):
        if condition is not None:
            self.add(condition)
        self.add(action(0x9D if condition is not None else 0x99, b"\0\0"))
        self.fixups.append((len(self.data) - 2, name))

    def finish(self):
        for pos, label in self.fixups:
            struct.pack_into("<h", self.data, pos, self.labels[label] - pos - 2)
        return bytes(self.data)


def function(params, body):
    header = b"\0" + struct.pack("<H", len(params))
    header += b"".join(param.encode() + b"\0" for param in params)
    header += struct.pack("<H", len(body))
    # DefineFunction's action length covers its header, not its function body.
    return action(0x9B, header) + body


def probe_actions(socket_port: int, session_id: str, interval_ms: int = 16) -> bytes:
    from flash_presentation import presentation_actions
    presentation = presentation_actions(session_id)
    root, mc = var("_root"), var("mc")
    socket = member(root, "__renpylens_socket")
    scan = Code()
    scan.jump("empty", member(mc, "_visible") + action(0x12))
    scan.jump("empty", member(mc, "_alpha") + push(0) + action(0x67) + action(0x12))
    scan.jump("empty", member(mc, "__renpylens_control_label"))
    scan.jump("empty", member(mc, "__renpylens_seen") + member(root, "__renpylens_tick") + action(0x49))
    scan.add(set_member(mc, "__renpylens_seen", member(root, "__renpylens_tick")))
    scan.add(local("out", push("")))
    scan.add(local("snapshot", call(mc, "getTextSnapshot")))
    scan.add(local("count", call(var("snapshot"), "getCount")))
    scan.jump("children", var("count") + push(0) + action(0x67) + action(0x12))
    # TextSnapshot includes static glyphs with no writable TextField. Dynamic
    # navigation on the same page does not cover these glyphs.
    scan.add(set_member(root, "__renpylens_unwritable_text", push(True)))
    # Native projectors can return an empty string with includeLineEndings=true.
    # Reconstruct lines from the glyph baselines instead.
    scan.add(local("runs", call(var("snapshot"), "getTextRunInfo", push(0), var("count"))))
    scan.add(local("i", push(0)))
    scan.add(local("start", push(0)))
    scan.label("glyph")
    scan.jump("tail", var("i") + member(var("runs"), "length") + action(0x48) + action(0x12))
    scan.add(local("run", var("runs") + var("i") + action(0x4E)))
    scan.jump("next_glyph", var("i") + push(0) + action(0x49))
    scan.jump("next_glyph", call(var("Math"), "abs", member(var("run"), "matrix_ty") + var("baseline") + action(0x0B))
              + call(var("Math"), "max", var("height"), member(var("run"), "height")) + push(2) + action(0x0D)
              + action(0x67) + action(0x12))
    scan.add(local("out", join(var("out"), call(var("snapshot"), "getText", var("start"), var("i")), push("\n"))))
    scan.add(local("start", var("i")))
    scan.label("next_glyph")
    scan.add(local("baseline", member(var("run"), "matrix_ty")))
    scan.add(local("height", member(var("run"), "height")))
    scan.add(local("i", var("i") + push(1) + action(0x47)))
    scan.jump("glyph")
    scan.label("tail")
    scan.add(local("out", join(var("out"), call(var("snapshot"), "getText", var("start"), var("count")))))
    scan.label("children")
    scan.add(mc + action(0x55))  # Enumerate2 leaves a null sentinel.
    scan.label("loop")
    scan.add(action(0x87, b"\x00"))
    scan.jump("done", push(None) + action(0x49))
    scan.add(local("child", mc + action(0x96, b"\x04\x00") + action(0x4E)))
    scan.jump("clip", var("child") + action(0x44) + push("movieclip") + action(0x49))
    scan.jump("loop", var("child") + var("TextField") + action(0x54) + action(0x12))
    scan.jump("loop", member(var("child"),"__renpylens_display_field"))
    scan.jump("loop", member(var("child"),"type") + push("input") + action(0x49))
    scan.jump("loop", member(var("child"), "_visible") + action(0x12))
    scan.jump("alpha_ok", member(member(var("child"),"__renpylens_entry"),"mirror"))
    scan.jump("loop", member(var("child"), "_alpha") + push(0) + action(0x67) + action(0x12))
    scan.label("alpha_ok")
    # Timeline fields and script aliases can refer to the same TextField.
    scan.jump("loop", member(var("child"), "__renpylens_seen") + member(root, "__renpylens_tick") + action(0x49))
    scan.add(set_member(var("child"), "__renpylens_seen", member(root, "__renpylens_tick")))
    scan.jump('skip_collect',member(root,'__renpylens_embedded')+action(0x12))
    scan.add(presentation['collect'])
    scan.label('skip_collect')
    # DefineEditText.WasStatic fields are already in getTextSnapshot().
    scan.jump("loop", member(var("child"), "__renpylens_snapshot_text"))
    scan.add(local("part", member(var("child"), "text")))
    scan.jump("append")
    scan.label("clip")
    scan.add(local("part", call(root, "__renpylens_scan", var("child"))))
    scan.label("append")
    scan.jump("loop", var("part") + push("") + action(0x49))
    scan.jump("first", var("out") + push("") + action(0x49))
    scan.add(local("out", join(var("out"), push("\n"), var("part"))))
    scan.jump("loop")
    scan.label("first")
    scan.add(local("out", var("part")))
    scan.jump("loop")
    scan.label("done")
    scan.add(var("out") + action(0x3E))
    scan.label("empty")
    scan.add(push("") + action(0x3E))

    envelope = json.dumps({
        "type": "current", "engine": "flash_avm1", "protocol_version": 3,
        "session_id": session_id, "graph_id": session_id, "screen_text": True,
    }, separators=(",", ":"))[:-1] + ',"event_seq":'
    tick = Code()
    tick.jump("scan", member(root, "__renpylens_connected"))
    tick.jump("done", member(root, "__renpylens_connecting"))
    tick.jump("done", global_call("getTimer") + member(root, "__renpylens_retry") + action(0x48))
    tick.add(set_member(root, "__renpylens_retry", global_call("getTimer") + push(2000) + action(0x47)))
    tick.add(set_member(root, "__renpylens_connecting", push(True)))
    tick.add(call(socket, "connect", push("127.0.0.1"), push(socket_port)) + action(0x17))
    tick.jump("done")
    tick.label("scan")
    tick.add(set_member(root, "__renpylens_tick", member(root, "__renpylens_tick") + push(1) + action(0x47)))
    tick.add(presentation['start'])
    tick.add(local("text", call(root, "__renpylens_scan", root)))
    tick.add(presentation['finish'])
    # Confirm on the next short poll; frame numbers are absent from identity.
    tick.jump("stable", var("text") + member(root, "__renpylens_candidate") + action(0x49))
    tick.add(set_member(root, "__renpylens_candidate", var("text")))
    tick.jump("done")
    tick.label("stable")
    tick.jump("done", var("text") + member(root, "__renpylens_last") + action(0x49))
    tick.add(set_member(root, "__renpylens_last", var("text")))
    tick.add(set_member(root, "__renpylens_seq", member(root, "__renpylens_seq") + push(1) + action(0x47)))
    tick.add(local("packet", join(
        push(envelope), member(root, "__renpylens_seq"), push(',"frame":'),
        member(root, "_currentframe"), push(',"state_version":'),
        member(root, "__renpylens_seq"), push(',"text_uri":"'),
        global_call("escape", var("text")), push('"}'))))
    tick.add(call(socket, "send", var("packet")) + action(0x17))
    tick.label("done")
    tick.add(push(None) + action(0x3E))

    on_connect = set_member(root, "__renpylens_connecting", push(False))
    on_connect += set_member(root, "__renpylens_connected", var("success"))
    on_connect += set_member(root, "__renpylens_last", push(None))
    on_connect += presentation['ready']
    on_connect += push(None) + action(0x3E)
    on_close = set_member(root, "__renpylens_connected", push(False))
    on_close += set_member(root, "__renpylens_connecting", push(False))
    on_close += presentation['clear']
    on_close += set_member(root,"__renpylens_embedded",push(False))
    on_close += push(None) + action(0x3E)

    # Re-entering frame 1 must not install a second poller or socket.
    setup = Code()
    setup.jump("end", _PROBE_GUARD)
    for name in ("tick", "seq", "retry"):
        setup.add(set_member(root, "__renpylens_" + name, push(0)))
    setup.add(set_member(root, "__renpylens_scan", function(["mc"], scan.finish())))
    setup.add(set_member(root, "__renpylens_poll", function([], tick.finish())))
    setup.add(set_member(root, "__renpylens_socket", push(0) + push("XMLSocket") + action(0x40)))
    setup.add(presentation['setup'])
    setup.add(set_member(socket, "onConnect", function(["success"], on_connect)))
    setup.add(set_member(socket, "onClose", function([], on_close)))
    setup.add(global_call("setInterval", member(root, "__renpylens_poll"), push(interval_ms)) + action(0x17))
    setup.label("end")
    return setup.finish() + b"\0"
