"""Restricted current-button classification client; no simulated state is returned."""
from copy import deepcopy
from .contracts import ServiceError


def classify_buttons(params):
    """Classify current buttons without an optional provider or native module."""
    from .fes import FesAnalysis
    script = FesAnalysis(params['script'])
    buttons = []
    for button in params['buttons']:
        analysis = script.branch(button['button'], button['object_index'],
                                 params['variables'], params['local_variables'])
        classification = ('story' if analysis['complete'] else
                          'system' if analysis['stop_reason'] == 'fes_no_exit' else 'unknown')
        buttons.append(dict(button=button['button'], object_index=button['object_index'],
                            classification=classification, stop_reason=analysis['stop_reason']))
    return dict(revision=params['revision'], buttons=buttons)


class FesCapture:
    def __init__(self, service=None):
        self.service = service

    @classmethod
    def from_context(cls, context):
        return cls(context.require('engines.fes.capture'))

    def classify(self, script, buttons, variables, local_variables, revision, validate_resource):
        validate_resource()
        identities = [dict(button=row['button'], object_index=row['object_index']) for row in buttons]
        params = dict(script=deepcopy(script), buttons=identities, variables=deepcopy(variables),
                      local_variables=deepcopy(local_variables or {}), revision=revision)
        result = self.service.call('classify', params) if self.service is not None else classify_buttons(params)
        validate_resource()
        if result['revision'] != revision or [dict(button=row['button'], object_index=row['object_index'])
                for row in result['buttons']] != identities:
            raise ServiceError('RESOURCE_CHANGED', 'FES capture identity or revision changed')
        return result['buttons']
