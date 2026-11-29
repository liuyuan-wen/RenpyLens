"""Explicit standalone native service composition for command-line tools."""
import tempfile

from renpylens_sdk.client import ServiceClient
from renpylens_sdk.contracts import ServiceError


class NativeServiceSession:
    def __init__(self, plugin_dir, service_name, caller_id, *, config=None,
                 unavailable_code='SERVICE_UNAVAILABLE'):
        from plugin_manager import PluginRegistry, read_manifest
        from plugin_runtime.external import external_definition
        from plugin_runtime.runtime import PluginDefinition, PluginRuntime
        self.directory = self.registry = self.runtime = None
        manifest = read_manifest(plugin_dir)
        if manifest.error:
            raise ServiceError(unavailable_code, manifest.error)
        try:
            self.directory = tempfile.TemporaryDirectory(prefix='renpylens-native-tool-')
            self.registry = PluginRegistry(self.directory.name)
            dependencies=[]
            if 'membership.features' in manifest.services.get('requires',{}):
                from config import load_config
                from copy import deepcopy
                settings=load_config()
                authorities=[m for m in PluginRegistry().discover()
                             if not m.error and 'membership.features' in m.services.get('provides',{})]
                if len(authorities)!=1:
                    raise ServiceError(unavailable_code,'An installed membership authority is required')
                def activate_settings(context):
                    from i18n import manager
                    def readonly(_):
                        raise ServiceError('READ_ONLY','Standalone diagnostic settings are read-only')
                    context.provide('settings',{
                        'settings.get':lambda _:dict(values=deepcopy(settings),revision=0),
                        'settings.patch':readonly,
                        'locale.get':lambda _:dict(locale=manager().locale,messages=manager().catalog(manager().locale))})
                from renpylens_sdk.services_generated import SERVICES
                dependencies=[external_definition(authorities[0],self.registry,settings),
                              PluginDefinition('native.tool.settings',provides={'settings':SERVICES['settings']},
                                               activate=activate_settings)]
            self.runtime = PluginRuntime([*dependencies,
                external_definition(manifest,self.registry,config or {}),
                PluginDefinition(caller_id,optional_requires=(service_name,))])
            self.registry.bind_runtime(self.runtime)
            self.runtime.start()
            self.service = ServiceClient(service_name,
                lambda method,params,**options:self.runtime.call(caller_id,service_name,method,params,**options),
                lambda:self.runtime.providers(caller_id,service_name))
            if not self.service.providers():
                raise ServiceError(unavailable_code, f'Native service {service_name} did not start')
        except BaseException:
            self.close()
            raise

    def close(self):
        runtime, self.runtime = self.runtime, None
        registry, self.registry = self.registry, None
        directory, self.directory = self.directory, None
        try:
            if runtime is not None: runtime.close()
        finally:
            try:
                if registry is not None: registry.stop()
            finally:
                if directory is not None: directory.cleanup()
