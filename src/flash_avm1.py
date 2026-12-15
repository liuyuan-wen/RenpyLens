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


def new_object(name):
    return push(0) + push(name) + action(0x40)


def increment(obj, name):
    return set_member(obj, name, member(obj, name) + push(1) + action(0x47))


def probe_actions(socket_port: int, session_id: str, interval_ms: int = 16) -> bytes:
    from flash_presentation import presentation_actions
    presentation = presentation_actions(session_id)
    root, mc = var("_root"), var("mc")
    socket = member(root, "__renpylens_socket")
    scan_top = member(root, "__renpylens_scan_top")
    scan_text = member(root, "__renpylens_scan_text")
    scan_watch = member(root, "__renpylens_scan_watch")
    watches = member(root, "__renpylens_watches")
    commands = member(root, "__renpylens_commands")
    due = member(root, "__renpylens_scan_due")
    delay = member(root, "__renpylens_scan_delay")
    fast = member(root, "__renpylens_scan_fast")
    get_timer = action(0x34)  # getTimer() is an AVM1 opcode, not a global function.
    wake = (set_member(root, "__renpylens_scan_due", push(0))
            + set_member(root, "__renpylens_scan_delay", push(interval_ms))
            + set_member(root, "__renpylens_scan_fast", push(True)))

    append = Code()
    append.jump("done", var("part") + push("") + action(0x49))
    append.jump("first", scan_text + push("") + action(0x49))
    append.add(set_member(root, "__renpylens_scan_text", join(scan_text, push("\n"), var("part"))))
    append.jump("done")
    append.label("first")
    append.add(set_member(root, "__renpylens_scan_text", var("part")))
    append.label("done")
    append.add(push(None) + action(0x3E))

    watch = (local("sample", new_object("Object"))
             + set_member(var("sample"), "object", var("object"))
             + set_member(var("sample"), "property", var("property"))
             + set_member(var("sample"), "value", var("value"))
             + call(scan_watch, "push", var("sample")) + action(0x17)
             + push(None) + action(0x3E))

    scan = Code()
    scan.jump("empty", member(mc, "_visible") + action(0x12))
    scan.jump("empty", member(mc, "_alpha") + push(0) + action(0x67) + action(0x12))
    scan.jump("empty", member(mc, "__renpylens_control_label"))
    scan.jump("empty", member(mc, "__renpylens_seen") + member(root, "__renpylens_tick") + action(0x49))
    scan.add(set_member(mc, "__renpylens_seen", member(root, "__renpylens_tick")))
    scan.add(call(root, "__renpylens_watch", mc, push("_currentframe"), member(mc, "_currentframe")) + action(0x17))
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
    scan.add(call(root, "__renpylens_append", var("out")) + action(0x17))
    # Enumerate2 cannot be suspended with its keys on the AVM stack. Copy one
    # clip's keys, then resume their lookups and child visits across polls.
    scan.add(local("keys", new_object("Array")))
    scan.add(mc + action(0x55))  # Enumerate2 leaves a null sentinel.
    scan.label("loop")
    scan.add(action(0x87, b"\x00"))
    scan.jump("done", push(None) + action(0x49))
    scan.add(call(var("keys"), "push", action(0x96, b"\x04\x00")) + action(0x17))
    scan.jump("loop")
    scan.label("done")
    scan.add(local("frame", new_object("Object")))
    for name, value in (("clip", mc), ("keys", var("keys")), ("index", push(0)), ("parent", scan_top)):
        scan.add(set_member(var("frame"), name, value))
    scan.add(set_member(root, "__renpylens_scan_top", var("frame")))
    scan.label("empty")
    scan.add(push(None) + action(0x3E))

    step = Code()
    step.add(local("budget", push(64)))
    step.label("loop")
    step.jump("done", scan_top + action(0x12))
    step.jump("done", var("budget") + push(0) + action(0x49))
    step.add(local("budget", var("budget") + push(1) + action(0x0B)))
    step.add(local("frame", scan_top))
    frame = var("frame")
    step.jump("pop", member(frame, "index") + member(member(frame, "keys"), "length") + action(0x48) + action(0x12))
    step.add(local("child", member(frame, "clip")
                   + member(frame, "keys") + member(frame, "index") + action(0x4E) + action(0x4E)))
    step.add(increment(frame, "index"))
    child = var("child")
    step.jump("clip", child + action(0x44) + push("movieclip") + action(0x49))
    step.jump("loop", child + var("TextField") + action(0x54) + action(0x12))
    step.jump("loop", member(child, "__renpylens_display_field"))
    step.jump("loop", member(child, "type") + push("input") + action(0x49))
    step.jump("loop", member(child, "_visible") + action(0x12))
    step.jump("alpha_ok", member(member(child, "__renpylens_entry"), "mirror"))
    step.jump("loop", member(child, "_alpha") + push(0) + action(0x67) + action(0x12))
    step.label("alpha_ok")
    # Timeline fields and script aliases can refer to the same TextField.
    step.jump("loop", member(child, "__renpylens_seen") + member(root, "__renpylens_tick") + action(0x49))
    step.add(set_member(child, "__renpylens_seen", member(root, "__renpylens_tick")))
    step.jump("skip_collect", member(root, "__renpylens_embedded") + action(0x12))
    step.add(presentation["collect"])
    step.label("skip_collect")
    # DefineEditText.WasStatic fields are already in getTextSnapshot().
    step.add(local("part", member(child, "text")))
    step.add(call(root, "__renpylens_watch", child, push("text"), var("part")) + action(0x17))
    step.jump("loop", member(child, "__renpylens_snapshot_text"))
    step.add(call(root, "__renpylens_append", var("part")) + action(0x17))
    step.jump("loop")
    step.label("clip")
    step.add(call(root, "__renpylens_scan", child) + action(0x17))
    step.jump("loop")
    step.label("pop")
    step.add(set_member(root, "__renpylens_scan_top", member(frame, "parent")))
    step.jump("loop")
    step.label("done")
    step.add(push(None) + action(0x3E))

    changed = Code()
    changed.add(local("count", call(var("Math"), "min", push(8), member(watches, "length"))))
    changed.label("loop")
    changed.jump("same", var("count") + push(0) + action(0x49))
    index = member(root, "__renpylens_watch_index")
    changed.jump("read", index + member(watches, "length") + action(0x48))
    changed.add(set_member(root, "__renpylens_watch_index", push(0)))
    changed.label("read")
    changed.add(local("sample", watches + index + action(0x4E)))
    changed.add(increment(root, "__renpylens_watch_index"))
    changed.jump("dirty", member(var("sample"), "object") + member(var("sample"), "property") + action(0x4E)
                 + member(var("sample"), "value") + action(0x49) + action(0x12))
    changed.add(local("count", var("count") + push(1) + action(0x0B)))
    changed.jump("loop")
    changed.label("dirty")
    changed.add(push(True) + action(0x3E))
    changed.label("same")
    changed.add(push(False) + action(0x3E))

    envelope = json.dumps({
        "type": "current", "engine": "flash_avm1", "protocol_version": 3,
        "session_id": session_id, "graph_id": session_id, "screen_text": True,
    }, separators=(",", ":"))[:-1] + ',"event_seq":'
    tick = Code()
    tick.jump("scan", member(root, "__renpylens_connected"))
    tick.jump("done", member(root, "__renpylens_connecting"))
    tick.jump("done", get_timer + member(root, "__renpylens_retry") + action(0x48))
    tick.add(set_member(root, "__renpylens_retry", get_timer + push(2000) + action(0x47)))
    tick.add(set_member(root, "__renpylens_connecting", push(True)))
    tick.add(call(socket, "connect", push("127.0.0.1"), push(socket_port)) + action(0x17))
    tick.jump("done")
    tick.label("scan")
    tick.jump("wake", var("timed") + action(0x12))
    tick.jump("wake", member(root, "_currentframe") + member(root, "__renpylens_root_frame") + action(0x49) + action(0x12))
    tick.jump("continue", scan_top)
    tick.jump("begin", get_timer + due + action(0x48) + action(0x12))
    tick.jump("done", call(root, "__renpylens_changed") + action(0x12))
    tick.label("wake")
    tick.add(wake)
    tick.add(set_member(root, "__renpylens_root_frame", member(root, "_currentframe")))
    tick.jump("continue", scan_top)
    tick.label("begin")
    tick.add(increment(root, "__renpylens_tick"))
    tick.add(set_member(root, "__renpylens_scan_text", push("")))
    tick.add(set_member(root, "__renpylens_scan_watch", new_object("Array")))
    tick.add(presentation["start"])
    tick.add(call(root, "__renpylens_scan", root) + action(0x17))
    tick.label("continue")
    tick.add(call(root, "__renpylens_scan_step") + action(0x17))
    tick.jump("done", scan_top)
    tick.add(set_member(root, "__renpylens_watches", scan_watch))
    tick.add(set_member(root, "__renpylens_watch_index", push(0)))
    tick.add(local("text", scan_text))
    tick.add(presentation["finish"])
    # Confirm on the next short poll; frame numbers are absent from identity.
    tick.jump("matched", var("text") + member(root, "__renpylens_candidate") + action(0x49))
    tick.add(set_member(root, "__renpylens_candidate", var("text")))
    tick.add(set_member(root, "__renpylens_scan_delay", push(interval_ms)))
    tick.add(set_member(root, "__renpylens_scan_fast", push(True)))
    tick.add(set_member(root, "__renpylens_scan_due", get_timer + delay + action(0x47)))
    tick.jump("done")
    tick.label("matched")
    tick.jump("schedule", fast)
    tick.add(set_member(root, "__renpylens_scan_delay",
                        call(var("Math"), "min", push(max(192, interval_ms)), delay + push(24) + action(0x47))))
    tick.label("schedule")
    tick.add(set_member(root, "__renpylens_scan_fast", push(False)))
    tick.add(set_member(root, "__renpylens_scan_due", get_timer + delay + action(0x47)))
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

    # The presentation registry is updated as a scan advances. Apply socket
    # controls at scan boundaries so its seen/revision checks use a full pass.
    dispatch = Code()
    dispatch.jump("poll", scan_top)
    dispatch.jump("poll", member(commands, "length") + action(0x12))
    dispatch.add(wake)
    dispatch.add(call(root, "__renpylens_on_data", call(commands, "shift")) + action(0x17))
    dispatch.jump("done")
    dispatch.label("poll")
    dispatch.add(call(root, "__renpylens_poll", push(True)) + action(0x17))
    dispatch.label("done")
    dispatch.add(push(None) + action(0x3E))
    on_data = Code()
    on_data.add(call(commands, "push", var("data")) + action(0x17))
    on_data.jump("done", scan_top)
    on_data.add(call(root, "__renpylens_dispatch") + action(0x17))
    on_data.label("done")
    on_data.add(push(None) + action(0x3E))

    on_connect = set_member(root, "__renpylens_connecting", push(False))
    on_connect += set_member(root, "__renpylens_connected", var("success"))
    on_connect += set_member(root, "__renpylens_last", push(None))
    on_connect += set_member(root, "__renpylens_candidate", push(None)) + wake
    on_connect += presentation['ready']
    on_connect += push(None) + action(0x3E)
    on_close = set_member(root, "__renpylens_connected", push(False))
    on_close += set_member(root, "__renpylens_connecting", push(False))
    on_close += presentation['clear']
    on_close += set_member(root,"__renpylens_embedded",push(False))
    on_close += set_member(root, "__renpylens_scan_top", push(None))
    on_close += set_member(root, "__renpylens_commands", new_object("Array"))
    on_close += push(None) + action(0x3E)

    # Re-entering frame 1 must not install a second poller or socket.
    setup = Code()
    setup.jump("end", _PROBE_GUARD)
    for name in ("tick", "seq", "retry", "watch_index"):
        setup.add(set_member(root, "__renpylens_" + name, push(0)))
    setup.add(wake)
    for name in ("commands", "watches"):
        setup.add(set_member(root, "__renpylens_" + name, new_object("Array")))
    for name, params, body in (
        ("append", ["part"], append.finish()), ("watch", ["object", "property", "value"], watch),
        ("scan", ["mc"], scan.finish()), ("scan_step", [], step.finish()), ("changed", [], changed.finish()),
        ("poll", ["timed"], tick.finish()), ("dispatch", [], dispatch.finish()),
    ):
        setup.add(set_member(root, "__renpylens_" + name, function(params, body)))
    setup.add(set_member(root, "__renpylens_socket", new_object("XMLSocket")))
    setup.add(presentation['setup'])
    setup.add(set_member(root, "__renpylens_on_data", member(socket, "onData")))
    setup.add(set_member(socket, "onData", function(["data"], on_data.finish())))
    setup.add(set_member(socket, "onConnect", function(["success"], on_connect)))
    setup.add(set_member(socket, "onClose", function([], on_close)))
    setup.add(global_call("setInterval", member(root, "__renpylens_dispatch"), push(interval_ms)) + action(0x17))
    setup.label("end")
    return setup.finish() + b"\0"
