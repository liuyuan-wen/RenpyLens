"""Deterministic, synthetic public session.text payload sequences."""
from .authoring_services import EVENTS, DEFINITIONS
from .contracts import validate


def _text(**changes):
    payload = dict(game_id='synthetic.game', session_id='session.1', display_id='display.1', sequence=1,
                   source='A synthetic greeting.', translation='', speaker='Guide', kind='dialogue',
                   state='complete', reason='advance', choices=[], target_lang='English')
    payload.update(changes)
    validate(payload, EVENTS['session.text'], DEFINITIONS)
    return payload


def dialogue_stream(**changes):
    return [_text(**{**changes, 'state': state, 'reason': 'advance' if index == 0 else 'update',
                     'translation': text}) for index, (state, text) in enumerate(
                         [('pending',''), ('partial','A'), ('partial','A greeting'), ('complete','A greeting.')])]


def dialogue_refresh(**changes):
    first = _text(**changes)
    return [first, _text(**{**first, 'reason': 'refresh'})]


def repeated_dialogue(**changes):
    first = _text(**changes)
    return [first, _text(**{**first, 'display_id': first['display_id']+'.next', 'sequence': first['sequence']+1})]


def session_change(**changes):
    first = _text(**changes)
    return [first, _text(**{**first, 'session_id': first['session_id']+'.next'})]


def language_change(**changes):
    first = _text(**changes)
    return [first, _text(**{**first, 'target_lang': 'French' if first['target_lang'] != 'French' else 'English', 'reason': 'refresh'})]
