"""Construct strict boundary validators from the repository's JSON schemas."""
from typing import Any, Literal, Union, ForwardRef
from pydantic import ConfigDict, Field, TypeAdapter, create_model


class SchemaModels:
    def __init__(self, schema, external=None):
        self.schemas = {'': schema, **(external or {})}
        self.models = {}

    def resolve(self, reference):
        document, fragment = reference.split('#', 1)
        name = fragment.rsplit('/', 1)[-1]
        key = (document, name)
        if key not in self.models:
            self.models[key] = ForwardRef(name)
            self.models[key] = self.type(self.schemas[document]['$defs'][name], name, document)
        return self.models[key]

    def type(self, spec, name='Value', document=''):
        if '$ref' in spec:
            return self.resolve(document + spec['$ref'] if spec['$ref'].startswith('#') else spec['$ref'])
        variants = spec.get('anyOf', spec.get('oneOf'))
        if variants:
            return Union[tuple(self.type(option, name + str(i), document) for i, option in enumerate(variants))]
        if 'enum' in spec:
            return Literal[tuple(spec['enum'])]
        kind = spec.get('type')
        if kind == 'array':
            return list[self.type(spec['items'], name + 'Item', document)]
        if kind == 'object':
            if 'properties' not in spec:
                extra = spec.get('additionalProperties', {})
                return dict[str, self.type(extra, document=document) if isinstance(extra, dict) else Any]
            fields = {}
            for key, value in spec['properties'].items():
                constraints = {new: value[old] for old, new in (
                    ('minimum', 'ge'), ('maximum', 'le'), ('exclusiveMinimum','gt'), ('exclusiveMaximum','lt'),
                    ('maxItems', 'max_length'), ('minItems','min_length'), ('maxLength','max_length'),
                    ('minLength', 'min_length'), ('pattern','pattern')) if old in value}
                default = value.get('default', ... if key in spec.get('required', []) else None)
                # Omission is different from null. Keep declared defaults while
                # avoiding synthetic nulls for optional, non-nullable fields.
                if 'default' not in value and key not in spec.get('required', []):
                    constraints['exclude_if'] = lambda item: item is None
                fields[key] = (self.type(value, name + '_' + key, document), Field(default=default, **constraints))
            return create_model(name, __config__=ConfigDict(
                strict=True, extra='forbid' if spec.get('additionalProperties') is False else 'allow'), **fields)
        return {'string': str, 'integer': int, 'number': float, 'boolean': bool, 'null': type(None)}.get(kind, Any)

    def adapter(self, spec, name):
        return TypeAdapter(self.type(spec, name))
