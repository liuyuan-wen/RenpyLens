"""Declarative and custom plugin interfaces use the same scoped backend."""
from .plugin_ui_service import PluginUIService
from core import plugin_examples
from core.service_clients.settings import SettingsClient
from renpylens_sdk.runtime_repository import clients
from core.service_clients.workflow_clients import TasksClient,WorkbenchClient


def activate(context, host):
    settings = SettingsClient(context)
    data = clients(context,settings.values['target_lang'])
    context.defer(data['cache'].close)
    ui = PluginUIService(settings=settings,tasks=TasksClient(context),workbench=WorkbenchClient(context,data['cache']),
        media=data['media'],host_call=host.host_call or (lambda *_:None),plugin_registry=host.registry)
    ui.plugin_api=host.components['plugin_api']
    context.defer(ui.close)
    def revoke(payload):
        ui.revoke(payload['plugin_id'])
    context.subscribe('kernel.scope_stopped',revoke)
    context.provide('plugins',{
        'plugins.examples':lambda _:plugin_examples.examples(),
        'plugins.install_example':lambda p:plugin_examples.install(lambda path:host.management.install(path, {}),p['plugin_id']),
        'plugins.web_call':ui.call,'plugins.page_open':ui.open_page,'plugins.page_close':lambda p:ui.close_page(p['instance'])})
    host.components['plugin_ui'] = ui
