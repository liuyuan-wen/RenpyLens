"""Operations that remain available when a feature grant ends."""


def feature_cleanup(feature, method, params):
    if method in ('close', 'cancel', 'operation.cancel', 'release', 'reset', 'restore', 'stop'):
        return True
    if feature == 'presentation.embedded':
        return (method in ('snapshot', 'operation.poll')
                or method == 'receive' and params.get('message', {}).get('type') == 'presentation_result'
                or method == 'operation.start' and (params.get('action') == 'invalidate'
                    or params.get('action') == 'mode' and params.get('mode') == 'overlay'))
    return False
