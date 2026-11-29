"""Public authoring clients implemented against host configuration and workflows."""
from core.plugin_api import PluginAPI


def activate(context, host):
    from core.feature_permissions import install
    context.defer(install(context.runtime, host.config, host.configuration))
    api=PluginAPI(host,context)
    host.components['plugin_api']=api
    context.defer(api.close)
    context.provide('plugin.config',{'get':lambda p:api.configuration(api.owner(),p),
        'patch':lambda p:api.configuration(api.owner(),p,True),'shortcuts':lambda _:api.shortcuts(api.owner())})
    context.provide('plugin.session',{'snapshot':lambda _:api.snapshot(),
        'games':lambda _:context.require('library').call('games.list',{})})
    context.provide('plugin.ui',{'choose_file':api.ui})
    context.provide('plugin.tasks',{'run':lambda p:api.command(api.owner(),p),
        'get':lambda p:api.task(api.owner(),p['task_id']),
        'cancel':lambda p:api.task(api.owner(),p['task_id'],True)})
    context.provide('capabilities',{'describe':lambda _:api.describe()})
