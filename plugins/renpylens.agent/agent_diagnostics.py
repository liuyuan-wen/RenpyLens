"""Read-only diagnostics. Only locally defined codes and public metadata leave here."""
import math
import platform
import re

from config import TRANSLATION_LANGUAGES
from plugin_runtime.feature_packages import FEATURE_OWNERS


_BRIDGE = {
    'bridge_install_required': 'install_game_integration',
    'bridge_update_required': 'update_game_integration',
    'restart_required': 'restart_game',
    'unsupported': 'select_game',
}
_ISSUES = {
    'no_game_selected': ('info', 'select_game'),
    'game_not_running': ('info', 'start_game'),
    'not_connected': ('warning', 'attach_game'),
    **{code: ('error', action) for code, action in _BRIDGE.items()},
    'provider_unconfigured': ('error', 'configure_provider'),
    'provider_unavailable': ('error', 'configure_provider'),
    'provider_rate_limited': ('warning', 'wait_rate_limit'),
    'embedded_unavailable': ('warning', 'check_membership'),
    'translation_failed': ('error', 'review_translation_status'),
    'control_disabled': ('info', 'enable_control'),
}


def _game_state(control):
    if hasattr(control, 'diagnostic_state'):
        return control.diagnostic_state()
    state = control.session_state()
    if not state.get('game_id'):
        return state
    return dict(state, bridge_requirement=control.bridge_requirement('start'))


def _schedule_issue(call, provider):
    snapshot = call('translation.schedule', 'status', {'provider_id': provider})
    if snapshot.get('provider_id', provider) != provider:
        return None
    delay = snapshot.get('retry_after')
    if type(delay) not in (int, float) or not math.isfinite(delay) or delay < 0:
        return None
    if snapshot.get('ready') is not (delay == 0):
        return None
    return 'provider_rate_limited' if delay else 'ready'


def collect_diagnostics(host, call, session_status, session_current, settings, *,
                        feature_access=None, provider_state=None, control_enabled=None):
    """Pass bound ReadQueries methods and optional, already computed local results.

    feature_access is a cached owner map, never runtime.feature_access (which
    starts verification). provider_state may carry an existing validator's
    provider_unconfigured/provider_unavailable result. Never inspect secrets.
    """
    issues, actions = [], []
    complete = True

    def report(code):
        severity, action = _ISSUES[code]
        issues.append({'code': code, 'severity': severity})
        if action not in actions:
            actions.append(action)

    def read(reader, *args):
        nonlocal complete
        try:
            result = reader(*args)
            if isinstance(result, dict):
                return result
        except Exception:
            # Optional components can disappear during a snapshot. Their
            # exceptions and payloads are private, even on partial success.
            pass
        complete = False
        return {}

    values = read(settings)
    status = read(session_status, {})
    current = read(session_current, {})
    control = host.components.get('agent_game_control')
    state = read(_game_state, control) if control is not None else {}
    game = {}
    for key in ('connected', 'running'):
        value = state.get(key, status.get(key))
        if type(value) is not bool:
            complete = False
        game[key] = value is True
    selected = state.get('game_id')
    requirement = state.get('bridge_requirement')
    if not isinstance(selected, str) or any(type(state.get(k)) is not bool for k in game):
        complete = False
    elif not selected:
        if game['connected'] or game['running']:
            complete = False
        else:
            report('no_game_selected')
    elif isinstance(requirement, str) and requirement in _BRIDGE:
        report(requirement)
    elif requirement != 'ready':
        complete = False
    elif not game['connected']:
        report('not_connected' if game['running'] else 'game_not_running')

    provider = values.get('translation_engine')
    if provider_state in ('provider_unconfigured', 'provider_unavailable'):
        report(provider_state)
        if provider_state == 'provider_unavailable':
            complete = False
    elif not isinstance(provider, str) or not provider or provider_state not in (None, 'ready'):
        complete = False
    else:
        try:
            outcome = _schedule_issue(call, provider)
        except Exception:
            outcome = None
        if outcome is None:
            complete = False
        elif outcome != 'ready':
            report(outcome)

    translation = {'state': 'unknown'}
    language = status.get('target_lang')
    if language in TRANSLATION_LANGUAGES:
        translation['target_lang'] = language
    mode = status.get('display_mode')
    if mode in ('overlay', 'embedded'):
        translation['display_mode'] = mode
        if mode == 'embedded':
            owner = FEATURE_OWNERS['presentation.embedded']
            entry = feature_access.get(owner) if isinstance(feature_access, dict) else None
            allowed = entry.get('allowed') if isinstance(entry, dict) else None
            if allowed is False:
                report('embedded_unavailable')
            elif allowed is not True:
                complete = False
    else:
        complete = False
    text_state = current.get('state')
    if text_state in ('pending', 'partial', 'ready', 'error', 'empty'):
        translation['state'] = text_state
        if text_state == 'error':
            report('translation_failed')
    elif current.get('status') != 'not_observed':
        complete = False

    if control_enabled is None:
        control_enabled = values.get('agent_control_enabled')
    if control_enabled is False:
        report('control_disabled')
    elif control_enabled is not True:
        complete = False
    version = values.get('version')
    if not isinstance(version, str) or not re.fullmatch(r'v?\d{1,5}(?:\.\d{1,5}){1,3}', version):
        version = ''
    return {'status': 'available' if complete else 'incomplete',
            'host': {'version': version, 'platform': platform.system()},
            'game': game, 'translation': translation,
            'issues': issues, 'available_actions': actions}
