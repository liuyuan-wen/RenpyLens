"""Language independent plugin boundary values and JSON schema validation.

This module deliberately depends only on the standard library. Native plugin
authors implement the same wire contract without importing the host.
"""
from __future__ import annotations

import json
import math
import re
from contextvars import ContextVar
from dataclasses import dataclass
import time
from renpylens_sdk import PluginError

PROTOCOL = 1
MAX_FRAME = 32 * 1024 * 1024
call_identity = ContextVar('plugin_call_identity', default=None)
call_cancelled = ContextVar('plugin_call_cancelled', default=None)
call_progress = ContextVar('plugin_call_progress', default=None)


def check_cancelled():
    signal = call_cancelled.get()
    if signal is not None and signal.is_set():
        raise ServiceError('CANCELLED', 'Request cancelled')


class CancellationSignal:
    """A request ends when its caller, provider, or explicit task ends."""
    def __init__(self, *signals):
        self.signals = tuple(signal for signal in signals if signal is not None)
    def is_set(self): return any(signal.is_set() for signal in self.signals)
    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while not self.is_set():
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0: return False
            time.sleep(min(.05, remaining) if remaining is not None else .05)
        return True


@dataclass(frozen=True)
class CallIdentity:
    plugin_id: str
    generation: int


def check_schema(schema, definitions=None):
    """Reject unsupported or malformed contracts at discovery, before activation."""
    definitions = definitions or {}
    if not isinstance(schema, dict):
        raise ServiceError('INVALID_SCHEMA', 'A contract schema must be an object')
    supported = {'$ref','type','properties','required','additionalProperties','items','oneOf','anyOf','enum',
                 'minItems','maxItems','minLength','maxLength','pattern','minimum','maximum',
                 'exclusiveMinimum','exclusiveMaximum','title','description','default'}
    if schema.keys() - supported:
        raise ServiceError('INVALID_SCHEMA','Unsupported schema keywords: '+', '.join(sorted(schema.keys()-supported)))
    if '$ref' in schema:
        reference = schema['$ref']
        if not isinstance(reference, str) or not reference.startswith('#/$defs/') or reference[8:] not in definitions:
            raise ServiceError('INVALID_SCHEMA', 'Unknown schema reference: ' + str(reference))
    kind = schema.get('type')
    if kind is not None and kind not in {'object','array','string','integer','number','boolean','null'}:
        raise ServiceError('INVALID_SCHEMA', 'Unsupported schema type: ' + str(kind))
    for key in ('oneOf', 'anyOf'):
        if key in schema:
            if not isinstance(schema[key], list) or not schema[key]:
                raise ServiceError('INVALID_SCHEMA', key + ' must contain schemas')
            for item in schema[key]: check_schema(item, definitions)
    for item in schema.get('properties', {}).values(): check_schema(item, definitions)
    if 'items' in schema: check_schema(schema['items'], definitions)
    extra = schema.get('additionalProperties')
    if isinstance(extra, dict): check_schema(extra, definitions)
    if extra is not None and not isinstance(extra,(dict,bool)):
        raise ServiceError('INVALID_SCHEMA','additionalProperties must be a schema or boolean')
    required = schema.get('required',[])
    if not isinstance(required,list) or any(not isinstance(key,str) for key in required) or len(set(required)) != len(required):
        raise ServiceError('INVALID_SCHEMA','required must contain unique property names')
    if set(required) - schema.get('properties',{}).keys():
        raise ServiceError('INVALID_SCHEMA','Required properties must have declared schemas')
    if 'pattern' in schema: re.compile(schema['pattern'])


def check_service(contract):
    if not isinstance(contract, dict) or not isinstance(contract.get('methods'), dict) or not contract['methods']:
        raise ServiceError('INVALID_SCHEMA', 'A service must declare its methods')
    definitions = contract.get('$defs', {})
    for schema in definitions.values(): check_schema(schema, definitions)
    for method in contract['methods'].values():
        if not isinstance(method, dict) or not {'params','result'} <= method.keys() or method.keys()-{'params','result','progress','reentrant','cleanup','startup_only'}:
            raise ServiceError('INVALID_SCHEMA', 'Each method declares params and result schemas')
        check_schema(method['params'], definitions)
        check_schema(method['result'], definitions)
        if 'progress' in method: check_schema(method['progress'], definitions)


class ServiceError(PluginError):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details

    def to_dict(self):
        return {"code": self.code, "message": str(self), "details": self.details}


class EditConflictError(ServiceError, ValueError):
    """A protected write could not use its captured scope or entry version."""
    def __init__(self, message):
        super().__init__('EDIT_CONFLICT', 'EDIT_CONFLICT: '+message)


@dataclass(frozen=True)
class CallScope:
    game_id: str = ""
    target_lang: str = ""
    generation: int = 0


def json_value(value):
    """Copy a boundary value and reject Python-only objects and nonfinite floats."""
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as error:
        raise ServiceError("INVALID_VALUE", "Service values must be finite JSON values") from error


def validate(value, schema, definitions=None, path="value"):
    """Validate the JSON-schema subset supported by public service contracts."""
    definitions = definitions or {}
    if "$ref" in schema:
        reference = schema["$ref"]
        if not reference.startswith("#/$defs/"):
            raise ServiceError("INVALID_SCHEMA", "Only local schema references are supported")
        return validate(value, definitions[reference.rsplit("/", 1)[-1]], definitions, path)
    variants = schema.get("oneOf", schema.get("anyOf"))
    if variants:
        matches = 0
        for option in variants:
            try:
                validate(value, option, definitions, path)
                matches += 1
            except ServiceError:
                pass
        if not matches or ("oneOf" in schema and matches != 1):
            raise ServiceError("INVALID_VALUE", f"{path} does not match the declared variants")
        return value
    kind = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "integer": int,
             "number": (int, float), "boolean": bool, "null": type(None)}
    if kind and (not isinstance(value, types[kind]) or
                 (kind in {"integer", "number"} and isinstance(value, bool))):
        raise ServiceError("INVALID_VALUE", f"{path} must be {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ServiceError("INVALID_VALUE", f"{path} is not an allowed value")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if set(schema.get("required", [])) - value.keys():
            raise ServiceError("INVALID_VALUE", f"{path} is missing required fields")
        if schema.get("additionalProperties") is False and value.keys() - properties.keys():
            raise ServiceError("INVALID_VALUE", f"{path} contains unknown fields: {', '.join(sorted(value.keys() - properties.keys()))}")
        for key, item in value.items():
            spec = properties.get(key, schema.get("additionalProperties", {}))
            if isinstance(spec, dict):
                validate(item, spec, definitions, f"{path}.{key}")
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", math.inf):
            raise ServiceError("INVALID_VALUE", f"{path} has an invalid number of items")
        for i, item in enumerate(value):
            validate(item, schema.get("items", {}), definitions, f"{path}[{i}]")
    elif isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", math.inf):
            raise ServiceError("INVALID_VALUE", f"{path} has an invalid length")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise ServiceError("INVALID_VALUE", f"{path} does not match its pattern")
    elif type(value) in (int, float):
        if not math.isfinite(value) or not schema.get("minimum", -math.inf) <= value <= schema.get("maximum", math.inf):
            raise ServiceError("INVALID_VALUE", f"{path} is outside its range")
        if 'exclusiveMinimum' in schema and value <= schema['exclusiveMinimum']:
            raise ServiceError('INVALID_VALUE', f'{path} is outside its range')
        if 'exclusiveMaximum' in schema and value >= schema['exclusiveMaximum']:
            raise ServiceError('INVALID_VALUE', f'{path} is outside its range')
    return value
