"""Small, Python 2 compatible value objects used by the semantic kernel.

The injected Ren'Py runtime can be Python 2, so this module deliberately uses
ordinary classes instead of dataclasses, typing annotations, or Enum.
"""

import hashlib
import json
from .runtime_compat import text as text_value


PRECISION_ORDER = {
    "exact": 0,
    "conservative": 1,
    "partial": 2,
    "unknown": 3,
    "external": 4,
}
STORY_RELEVANCE = (
    "narrative", "control", "state", "presentation", "definition", "unknown",
)


def merge_precision(values):
    return max(values or ["exact"], key=lambda value: PRECISION_ORDER.get(value, 3))


def _json_value(value):
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    if isinstance(value, list):
        return [_json_value(item) for item in value]
    if isinstance(value, dict):
        return dict((key, _json_value(item)) for key, item in value.items())
    return value


class SourceLocation(object):
    __slots__ = ("path", "line", "column")

    def __init__(self, path="", line=None, column=None):
        normalized = str(path or "").replace("\\", "/")
        while normalized.startswith("./"):
            normalized = normalized[2:]
        if normalized.lower().startswith("game/"):
            normalized = normalized[5:]
        if normalized.lower().endswith(".rpyc"):
            normalized = normalized[:-5] + ".rpy"
        self.path = normalized
        self.line = line
        self.column = column

    def to_dict(self):
        return {"path": self.path, "line": self.line, "column": self.column}

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        return cls(value.get("path", value.get("filename", "")),
                   value.get("line"), value.get("column"))


class SymbolRef(object):
    __slots__ = ("kind", "name", "owner", "base", "member", "index", "precision")

    def __init__(self, kind="unknown", name="", owner="", base=None,
                 member="", index=None, precision="exact"):
        self.kind = str(kind or "unknown")
        self.name = str(name or "")
        self.owner = str(owner or "")
        self.base = base
        self.member = str(member or "")
        self.index = index
        self.precision = str(precision or "exact")

    @classmethod
    def store(cls, name, precision="exact"):
        return cls("store", name=name, precision=precision)

    @classmethod
    def persistent(cls, name, precision="exact"):
        return cls("persistent", name=name, precision=precision)

    @classmethod
    def local(cls, name, owner="", precision="exact"):
        return cls("local", name=name, owner=owner, precision=precision)

    @classmethod
    def unknown(cls, name="*", precision="unknown"):
        return cls("unknown", name=name, precision=precision)

    def display(self):
        if self.kind == 'function_default':
            return self.owner + '.default.' + self.name
        if self.kind == 'module':
            return self.owner + '.' + self.name
        if self.kind in ("store", "persistent", "local"):
            prefix = "" if self.kind == "store" else self.kind + "."
            return prefix + self.name
        if self.kind == "attribute":
            base = self.base.display() if hasattr(self.base, "display") else str(self.base or "")
            return base + "." + self.member
        if self.kind == "subscript":
            base = self.base.display() if hasattr(self.base, "display") else str(self.base or "")
            index = self.index.source if hasattr(self.index, "source") else str(self.index or "?")
            return "%s[%s]" % (base, index)
        return self.name or "*"

    def to_dict(self):
        return {
            "kind": self.kind,
            "name": self.name,
            "owner": self.owner,
            "base": _json_value(self.base),
            "member": self.member,
            "index": _json_value(self.index),
            "precision": self.precision,
        }

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        base = value.get("base")
        if isinstance(base, dict) and "kind" in base:
            base = cls.from_dict(base)
        index = value.get("index")
        if isinstance(index, dict) and "source" in index:
            index = ExprIR.from_dict(index)
        return cls(value.get("kind", "unknown"), value.get("name", ""),
                   value.get("owner", ""), base, value.get("member", ""),
                   index, value.get("precision", "exact"))


class ExprIR(object):
    __slots__ = ("source", "reads", "precision", "constant_known", "constant_value",
                 "parse_error")

    def __init__(self, source="", reads=(), precision="exact", constant_known=False,
                 constant_value=None, parse_error=""):
        self.source = text_value(source or "")
        self.reads = tuple(reads or ())
        self.precision = str(precision or "exact")
        self.constant_known = bool(constant_known)
        self.constant_value = constant_value
        self.parse_error = str(parse_error or "")

    def to_dict(self):
        result = {
            "source": self.source,
            "reads": [_json_value(item) for item in self.reads],
            "precision": self.precision,
            "constant_known": self.constant_known,
        }
        if self.constant_known:
            result["constant_value"] = _json_value(self.constant_value)
        if self.parse_error:
            result["parse_error"] = self.parse_error
        return result

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        raw_reads = value.get("reads", [])
        if raw_reads == "*":
            raw_reads = ["*"]
        elif isinstance(raw_reads, (str, bytes)):
            raw_reads = [raw_reads]
        return cls(value.get("source", ""),
                   [SymbolRef.from_dict(item) if isinstance(item, dict) else SymbolRef.unknown(str(item))
                    for item in raw_reads],
                   value.get("precision", "exact"), value.get("constant_known", False),
                   value.get("constant_value"), value.get("parse_error", ""))


class EffectIR(object):
    __slots__ = ("kind", "target", "operator", "expression", "may_read", "may_write",
                 "precision", "reason", "value_known", "value", "guard", "scopes", "narrative_role", "narrative_writes")

    def __init__(self, kind="unknown", target=None, operator="", expression=None,
                 may_read=(), may_write=(), precision="exact", reason="",
                 value_known=False, value=None, guard=None, scopes=(), narrative_role="", narrative_writes=None):
        self.kind = str(kind or "unknown")
        self.target = target
        self.operator = str(operator or "")
        self.expression = expression
        self.may_read = tuple(may_read or ())
        self.may_write = tuple(may_write or ())
        self.precision = str(precision or "exact")
        self.reason = str(reason or "")
        self.value_known = bool(value_known)
        self.value = value
        self.guard = guard
        self.scopes = tuple(scopes or ())
        self.narrative_role = narrative_role
        self.narrative_writes = tuple(narrative_writes) if narrative_writes is not None else None

    def to_dict(self):
        result = {
            "kind": self.kind,
            "target": _json_value(self.target),
            "operator": self.operator,
            "expression": _json_value(self.expression),
            "may_read": [_json_value(item) for item in self.may_read],
            "may_write": [_json_value(item) for item in self.may_write],
            "precision": self.precision,
            "reason": self.reason,
            "value_known": self.value_known,
        }
        if self.value_known:
            result["value"] = _json_value(self.value)
        if self.guard is not None:
            result["guard"] = _json_value(self.guard)
        if self.scopes:
            result["scopes"] = _json_value(self.scopes)
        if self.narrative_role:
            result["narrative_role"] = self.narrative_role
        if self.narrative_writes is not None:
            result["narrative_writes"] = list(self.narrative_writes)
        return result

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        def symbols(raw):
            if raw == "*":
                return [SymbolRef.unknown()]
            if isinstance(raw, (str, bytes)):
                return [SymbolRef.store(raw)]
            return [SymbolRef.from_dict(item) if isinstance(item, dict)
                    else SymbolRef.store(item) for item in (raw or [])]
        target = value.get("target")
        if isinstance(target, dict):
            target = SymbolRef.from_dict(target)
        elif isinstance(target, (str, bytes)) and target:
            target = SymbolRef.store(target)
        expression = value.get("expression")
        if isinstance(expression, dict):
            expression = ExprIR.from_dict(expression)
        return cls(value.get("kind", "unknown"), target, value.get("operator", ""),
                   expression,
                   symbols(value.get("may_read", [])),
                   symbols(value.get("may_write", [])),
                   value.get("precision", "exact"), value.get("reason", ""),
                   value.get("value_known", False), value.get("value"),
                   ExprIR.from_dict(value["guard"]) if isinstance(value.get("guard"), dict) else value.get("guard"),
                   value.get("scopes", ()), value.get("narrative_role", ""), value.get("narrative_writes"))


class NodeRef(object):
    __slots__ = ("graph_id", "node_id", "structural_id", "content_hash")

    def __init__(self, graph_id="", node_id="", structural_id="", content_hash=""):
        self.graph_id = str(graph_id or "")
        self.node_id = str(node_id or "")
        self.structural_id = str(structural_id or "")
        self.content_hash = str(content_hash or "")

    def to_dict(self):
        return {"graph_id": self.graph_id, "node_id": self.node_id,
                "structural_id": self.structural_id, "content_hash": self.content_hash}

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        return cls(value.get("graph_id", ""), value.get("node_id", ""),
                   value.get("structural_id", ""), value.get("content_hash", ""))


class CallArgumentIR(object):
    """One source-order argument at a Ren'Py call site."""

    __slots__ = ("index", "keyword", "expression", "unpacking", "precision")

    def __init__(self, index=0, keyword=None, expression=None, unpacking="",
                 precision="exact"):
        self.index = int(index or 0)
        self.keyword = keyword if keyword is None else str(keyword)
        self.expression = expression or ExprIR()
        self.unpacking = str(unpacking or "")
        self.precision = str(precision or "exact")

    def to_dict(self):
        return {"index": self.index, "keyword": self.keyword,
                "expression": _json_value(self.expression),
                "unpacking": self.unpacking, "precision": self.precision}

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        expression = value.get("expression")
        if isinstance(expression, dict):
            expression = ExprIR.from_dict(expression)
        return cls(value.get("index", 0), value.get("keyword"), expression,
                   value.get("unpacking", ""), value.get("precision", "exact"))


class FormalBindingIR(object):
    """Map one callee local formal to an argument or default expression."""

    __slots__ = ("formal", "source_kind", "argument_index", "expression",
                 "precision", "reason")

    def __init__(self, formal=None, source_kind="unknown", argument_index=None,
                 expression=None, precision="unknown", reason=""):
        self.formal = formal or SymbolRef.unknown()
        self.source_kind = str(source_kind or "unknown")
        self.argument_index = argument_index
        self.expression = expression
        self.precision = str(precision or "unknown")
        self.reason = str(reason or "")

    def to_dict(self):
        result = {"formal": _json_value(self.formal), "source_kind": self.source_kind,
                  "argument_index": self.argument_index,
                  "expression": _json_value(self.expression),
                  "precision": self.precision, "reason": self.reason}
        return result

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        formal = value.get("formal")
        expression = value.get("expression")
        return cls(SymbolRef.from_dict(formal) if isinstance(formal, dict) else SymbolRef.unknown(),
                   value.get("source_kind", "unknown"), value.get("argument_index"),
                   ExprIR.from_dict(expression) if isinstance(expression, dict) else expression,
                   value.get("precision", "unknown"), value.get("reason", ""))


class CallSiteIR(object):
    """Static call/return contract shared by StoryGraph and GraphMachine."""

    __slots__ = ("target", "dynamic_target", "arguments", "formal_bindings",
                 "return_continuation", "effects", "precision", "reason")

    def __init__(self, target=None, dynamic_target=False, arguments=(),
                 formal_bindings=(), return_continuation=None, effects=(),
                 precision=None, reason=""):
        self.target = target
        self.dynamic_target = bool(dynamic_target)
        self.arguments = tuple(arguments or ())
        self.formal_bindings = tuple(formal_bindings or ())
        self.return_continuation = return_continuation
        self.effects = tuple(effects or ())
        self.precision = precision or PrecisionSet()
        self.reason = str(reason or "")

    def to_dict(self):
        return {
            "target": _json_value(self.target), "dynamic_target": self.dynamic_target,
            "arguments": [_json_value(item) for item in self.arguments],
            "formal_bindings": [_json_value(item) for item in self.formal_bindings],
            "return_continuation": _json_value(self.return_continuation),
            "effects": [_json_value(item) for item in self.effects],
            "precision": _json_value(self.precision), "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        target = value.get("target")
        continuation = value.get("return_continuation")
        precision = value.get("precision")
        return cls(
            NodeRef.from_dict(target) if isinstance(target, dict) else target,
            value.get("dynamic_target", False),
            [CallArgumentIR.from_dict(item) for item in value.get("arguments", [])],
            [FormalBindingIR.from_dict(item) for item in value.get("formal_bindings", [])],
            NodeRef.from_dict(continuation) if isinstance(continuation, dict) else continuation,
            [EffectIR.from_dict(item) for item in value.get("effects", [])],
            PrecisionSet.from_dict(precision), value.get("reason", ""),
        )


class PrecisionSet(object):
    __slots__ = ("topology", "state", "content")

    def __init__(self, topology="exact", state="exact", content="exact"):
        self.topology = topology or "exact"
        self.state = state or "exact"
        self.content = content or "exact"

    def to_dict(self):
        return {"topology": self.topology, "state": self.state, "content": self.content}

    @classmethod
    def from_dict(cls, value):
        if isinstance(value, (str, bytes)):
            return cls(value, value, value)
        value = value or {}
        return cls(value.get("topology", "exact"), value.get("state", "exact"),
                   value.get("content", "exact"))


class ScreenActionIR(object):
    """One statically described Screen Language action."""

    __slots__ = ("action_id", "kind", "guard", "target", "value", "arguments",
                 "children", "effects", "precision", "provenance", "reason", "call_arguments")

    def __init__(self, action_id="", kind="unknown", guard=None, target=None,
                 value=None, arguments=(), children=(), effects=(), precision=None,
                 provenance="", reason="", call_arguments=()):
        self.action_id = str(action_id or "")
        self.kind = str(kind or "unknown")
        self.guard = guard
        self.target = target
        self.value = value
        self.arguments = tuple(arguments or ())
        self.children = tuple(children or ())
        self.effects = tuple(effects or ())
        self.precision = precision or PrecisionSet()
        self.provenance = str(provenance or "")
        self.reason = str(reason or "")
        self.call_arguments = tuple(call_arguments or ())

    def to_dict(self):
        return {
            "action_id": self.action_id, "kind": self.kind,
            "guard": _json_value(self.guard), "target": _json_value(self.target),
            "value": _json_value(self.value),
            "arguments": [_json_value(item) for item in self.arguments],
            "call_arguments": [_json_value(item) for item in self.call_arguments],
            "children": [_json_value(item) for item in self.children],
            "effects": [_json_value(item) for item in self.effects],
            "precision": _json_value(self.precision),
            "provenance": self.provenance, "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, value):
        value = value or {}
        guard = value.get("guard")
        action_value = value.get("value")
        return cls(
            value.get("action_id", ""), value.get("kind", "unknown"),
            ExprIR.from_dict(guard) if isinstance(guard, dict) else guard,
            value.get("target"),
            ExprIR.from_dict(action_value) if isinstance(action_value, dict) else action_value,
            [ExprIR.from_dict(item) if isinstance(item, dict) else item
             for item in value.get("arguments", [])],
            [cls.from_dict(item) for item in value.get("children", [])],
            [EffectIR.from_dict(item) for item in value.get("effects", [])],
            PrecisionSet.from_dict(value.get("precision")),
            value.get("provenance", ""), value.get("reason", ""),
            [CallArgumentIR.from_dict(item) for item in value.get("call_arguments", [])],
        )


def stable_digest(value, prefix="", length=32):
    payload = json.dumps(_json_value(value), ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8", "surrogatepass")
    return prefix + hashlib.sha256(payload).hexdigest()[:length]
