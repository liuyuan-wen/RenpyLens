"""Author tests: contract-checked mocks and deterministic events, without a host."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
import uuid

from . import PluginContext
from .contracts import ServiceError, validate
from .authoring_services import SERVICES, EVENTS, DEFINITIONS


class TestContext(PluginContext):
    __test__=False
    def __init__(self, root, data_dir, *, metadata=None, services=None):
        self.root=Path(root)
        self.manifest=json.loads((self.root/'plugin.json').read_text('utf-8'))
        self.signal=threading.Event()
        self.mocks=services or {}
        self.calls=[]
        self.threads=[]
        self.logs=[]
        self.progress_updates=[]
        self.delivered_events=[]
        self.saved={row['id']:deepcopy(row.get('default','')) for row in self.manifest.get('settings',[])}
        self.revision=0
        super().__init__({'plugin_id':self.manifest['id'],'resource_dir':str(root),'data_dir':str(data_dir),
            'settings':self.saved,**(metadata or {})},self.remote,self.signal.is_set,spawn=self.background)
    def remote(self, method, params, **options):
        self.calls.append((method,deepcopy(params)))
        if method=='log':self.logs.append(params);return
        if method=='ui.progress':self.progress_updates.append(deepcopy(params));return
        if method=='events.subscribe':return
        if method=='events.emit':return self.event(params['event'],params['payload'])
        if method=='services.providers':return list(self.mocks.get(params['service'],{}))
        if method!='services.call':raise AssertionError('Mock this host operation: '+method)
        service,operation=params['service'],params['method']
        contract=SERVICES.get(service,self.manifest.get('services',{}).get('provides',{}).get(service,{}))
        spec=contract.get('methods',{}).get(operation)
        if spec:validate(params['params'],spec['params'],contract.get('$defs'))
        if service=='plugin.config':
            if operation=='shortcuts':return {row['id']:row.get('keys','') for row in self.manifest.get('ui',{}).get('shortcuts',[])}
            p=params['params'];game=p.get('game_id')
            values=self.saved.setdefault('games',{}).setdefault(game,{}) if game else self.saved
            if operation=='patch':
                if p.get('expected_revision',self.revision)!=self.revision:raise ServiceError('CONFIG_CONFLICT','Settings changed')
                values.update(deepcopy(p['fields']));self.revision+=1
            result={'values':deepcopy(values),'revision':self.revision}
        elif service=='plugin.session':result=[] if operation=='games' else {'scope':{'game_id':'','target_lang':'English','generation':0},'text':{}}
        else:
            providers=self.mocks.get(service,{})
            selected=params.get('provider') or next(iter(providers),None)
            if selected is None:raise ServiceError('SERVICE_UNAVAILABLE','Mock service is unavailable: '+service)
            result=providers[selected][operation](params['params'])
        if spec:validate(result,spec['result'],contract.get('$defs'))
        return deepcopy(result)
    def mock_service(self, service, handlers, *, provider='mock'):
        self.mocks.setdefault(service,{})[provider]=handlers
    def event(self, name, payload):
        schema=EVENTS.get(name,self.manifest.get('events',{}).get(name))
        if schema:validate(payload,schema,DEFINITIONS)
        self.delivered_events.append((name,deepcopy(payload)))
        for callback in tuple(self._subscriptions.get(name,())):callback(deepcopy(payload))
    def background(self, operation, name):
        thread=threading.Thread(target=lambda:operation(self),name=name,daemon=True)
        self.threads.append(thread);thread.start()
        return self.signal.set
    def close(self):
        self.signal.set()
        for thread in self.threads:thread.join(timeout=2)
        for release in reversed(self._releases):release()


class HttpMock:
    """Use httpx's actual request/response types with a deterministic transport."""
    def __init__(self, handler):
        import httpx
        self.client=httpx.Client(transport=httpx.MockTransport(handler))
    def request(self, method, url, **kwargs):
        response=self.client.request(method,url,**kwargs);response.raise_for_status();return response
    def get(self, url, **kwargs):return self.request('GET',url,**kwargs)
    def post(self, url, **kwargs):return self.request('POST',url,**kwargs)
    def close(self):self.client.close()


class PluginTestCase(unittest.TestCase):
    def context(self, root=None, **kwargs):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        context=TestContext(Path(root or Path.cwd()),temporary.name,**kwargs)
        self.addCleanup(context.close)
        return context
    def activate(self, context):
        from .developer import check_plugin
        manifest=check_plugin(context.root)
        module_name,class_name=manifest['entrypoint'].split(':')
        namespace='_plugin_test_'+uuid.uuid4().hex
        import types
        package=types.ModuleType(namespace);package.__path__=[str(context.root)];sys.modules[namespace]=package
        previous=list(sys.path)
        sys.path[:0]=[str(context.root),str(context.root/'vendor')]
        def cleanup():
            sys.path[:]=previous
            for name in list(sys.modules):
                if name==namespace or name.startswith(namespace+'.'):sys.modules.pop(name,None)
        self.addCleanup(cleanup)
        module=__import__(namespace+'.'+module_name,fromlist=[class_name])
        plugin=getattr(module,class_name)()
        if hasattr(plugin,'activate'):plugin.activate(context)
        expected=manifest.get('services',{}).get('provides',{})
        for name,contract in expected.items():
            contract=SERVICES.get(name,contract)
            self.assertEqual(set(context._services[name]),set(contract['methods']))
        return plugin
