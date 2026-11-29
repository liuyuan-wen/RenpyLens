"""Legacy public names forwarding to the binary channel; no identity algorithm."""
from core.builtin_channel import service, operation

NO_EXPIRY = '__NO_EXPIRY__'


def get_hwid():
    return service().call('device',{})


def effective_builtin_key(config):
    return service().call('effective',{'config':config})


def _extract_expiry(data):
    return service().call('expiry_value',{'data':data})


def register_trial_key(hwid, trial_key_url):
    # Device identity is computed inside the binary, not accepted from callers.
    result = operation(service(),'access.trial',{'config':{'trial_key_url':trial_key_url}})
    return {'key':result['patch']['builtin_free_api_key'],'expires':result['expires'],'message':result['message']}


def fetch_key_info(hwid, api_key, trial_key_url):
    result = operation(service(),'access.refresh',{'config':{
        'builtin_api_key':api_key,'trial_key_url':trial_key_url}})
    return result['info']


def fetch_trial_key_expiry(hwid, api_key, trial_key_url):
    result = operation(service(),'access.expiry',{'config':{
        'builtin_api_key':api_key,'trial_key_url':trial_key_url}})
    return result['expiry']
