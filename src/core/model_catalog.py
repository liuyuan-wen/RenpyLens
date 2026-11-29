"""Read provider model catalogs without sending inference requests."""
from copy import deepcopy
import re

import httpx

from config import DEFAULT_CONFIG
from i18n import tr
from provider_registry import is_model_permission_marker, resolve_provider, update_provider
from translator import _normalize_openai_chat_url


def _endpoint(provider):
    base = provider.url.rstrip('/')
    if provider.protocol == 'gemini':
        base = re.sub(r'/(v1beta|v1)/models(?:/.*)?$', r'/\1', base)
        return base + ('/models' if re.search(r'/v1(?:beta)?$', base) else '/v1beta/models')
    if provider.protocol == 'anthropic':
        base = base.removesuffix('/messages')
        return base + ('/models' if base.endswith('/v1') else '/v1/models')
    if provider.protocol == 'ollama':
        for suffix in ('/v1/chat/completions', '/api/chat', '/api/generate', '/api/tags', '/v1'):
            if base.endswith(suffix):
                base = base[:-len(suffix)]
                break
        return base + ('/tags' if base.endswith('/api') else '/api/tags')
    path = '/api/paas/v4/chat/completions' if provider.protocol == 'zhipu' else provider.chat_path
    return _normalize_openai_chat_url(base, chat_path=path).removesuffix('/chat/completions') + '/models'


def _model_records(data, key):
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise ValueError()
    return data[key]


def _model_id(record, key):
    model = record.get(key) if isinstance(record, dict) else None
    if not isinstance(model, str) or not model.strip():
        raise ValueError()
    return model.strip()


def _check_response(response):
    if response.is_error:
        response.raise_for_status()


def fetch_models(config, provider_id, fields=None, *, transport=None, registry=None, builtin_channel=None):
    config = deepcopy(config)
    fields = fields or {}
    if set(fields) - {'url', 'api_key'}:
        raise ValueError('Only URL and API key overrides are supported')
    update_provider(config, provider_id, **fields)
    provider = resolve_provider(config, provider_id)
    if provider is None or provider.protocol == 'plugin':
        raise ValueError(str(tr('desktop.models_unsupported')))
    if provider.protocol == 'builtin':
        from core.builtin_channel import service, operation
        channel = service(channel=builtin_channel, registry=registry)
        config['builtin_default_model'] = DEFAULT_CONFIG['builtin_model']
        config['builtin_recommended_models'] = list(provider.recommended_models)
        key = channel.call('effective', {'config': config})
        client = channel.call('client.open', {'config': config, 'key': key})['client']
        try:
            return operation(channel, 'models', client=client)
        except Exception as error:
            from renpylens_sdk.contracts import ServiceError
            if isinstance(error,ServiceError):
                if error.code == 'MODELS_INVALID':
                    raise ValueError(str(tr('desktop.models_invalid'))) from error
                if error.code == 'MODELS_HTTP':
                    raise RuntimeError(str(tr('desktop.models_http_error',status=error.details['status']))) from error
                exception = getattr(httpx,(error.details or {}).get('exception',''),None)
                if isinstance(exception,type) and issubclass(exception,httpx.TimeoutException):
                    raise TimeoutError(str(tr('desktop.models_timeout'))) from error
                if isinstance(exception,type) and issubclass(exception,httpx.RequestError):
                    raise RuntimeError(str(tr('desktop.models_connection_failed'))) from error
            raise
        finally:
            channel.call('client.close', {'client': client})
    headers = {'Accept': 'application/json'}
    params = {}
    if provider.protocol == 'gemini':
        headers['x-goog-api-key'] = provider.api_key
        params['pageSize'] = 1000
    elif provider.protocol == 'anthropic':
        headers.update({'x-api-key': provider.api_key, 'anthropic-version': '2023-06-01'})
        params['limit'] = 1000
    elif provider.api_key:
        headers['Authorization'] = 'Bearer ' + provider.api_key
    models = []
    seen_models = set()
    seen_pages = set()
    expand_team_models = False
    try:
        with httpx.Client(timeout=config.get('api_timeout_seconds', 60), trust_env=False,
                          transport=transport) as client:
            while True:
                response = client.get(_endpoint(provider), headers=headers, params=params)
                _check_response(response)
                data = response.json()
                records = _model_records(data, 'models' if provider.protocol in {'gemini', 'ollama'} else 'data')
                for record in records:
                    key = 'name' if provider.protocol in {'gemini', 'ollama'} else 'id'
                    model = _model_id(record, key)
                    if provider.protocol == 'gemini':
                        model = model.removeprefix('models/')
                    if is_model_permission_marker(model):
                        expand_team_models |= model in {'all-team-models', 'all-proxy-models'}
                        continue
                    if model not in seen_models:
                        seen_models.add(model)
                        models.append(model)
                if provider.protocol == 'gemini':
                    token, page_key = data.get('nextPageToken'), 'pageToken'
                elif data.get('has_more'):
                    token = data.get('last_id') or (records[-1].get('id') if records else None)
                    page_key = 'after_id' if provider.protocol == 'anthropic' else 'after'
                    if not token:
                        raise ValueError()
                else:
                    token = None
                if not token:
                    break
                if not isinstance(token, str) or token in seen_pages:
                    raise ValueError()
                seen_pages.add(token)
                params[page_key] = token
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        if status == 403:
            raise RuntimeError(str(tr('desktop.models_forbidden'))) from error
        raise RuntimeError(str(tr('desktop.models_http_error', status=status))) from error
    except httpx.TimeoutException as error:
        raise TimeoutError(str(tr('desktop.models_timeout'))) from error
    except httpx.RequestError as error:
        raise RuntimeError(str(tr('desktop.models_connection_failed'))) from error
    except ValueError as error:
        raise ValueError(str(tr('desktop.models_invalid'))) from error
    return models
