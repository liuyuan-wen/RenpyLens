"""Workbench, scoped edits and batch jobs own their resources in one plugin."""
from provider_registry import provider_connection_fields_changed
import threading
from dataclasses import asdict
from .workbench_service import WorkbenchService
from core.tasks import TaskService
from core.bulk_translation import SessionTranslationFailures
from core.service_clients.settings import SettingsClient
from renpylens_sdk.runtime_repository import clients
from core.service_clients.engine_client import EngineClient
from core.service_clients.gameplay_client import SessionClient, LiveClient


def activate(context, host):
    settings = SettingsClient(context)
    data = clients(context, settings.values['target_lang'])
    publish = host.publish or (lambda *_:None)
    def task_event(name, payload):
        publish(name,payload)
        if name == 'task': context.emit('workflow.task', {'active':payload['state'] in ('running','cancelling')})
    tasks = TaskService(task_event)
    failures = SessionTranslationFailures()
    if 'workbench_drafts' not in host.components:
        from core.workbench_drafts import WorkbenchDraftRegistry
        host.components.setdefault('workbench_drafts', WorkbenchDraftRegistry())
    workflow = WorkbenchService(drafts=host.components['workbench_drafts'],
        config=settings.values, cache=data['cache'],library=data['library'],translation=LiveClient(context),
        session=SessionClient(context), tasks=tasks,failures=failures, media=data['media'],
        publish=publish,host_call=host.host_call or (lambda *_:None),state_lock=threading.RLock(),
        db_path=host.db_path,plugin_registry=host.registry,engines=EngineClient(context))
    # Register cleanup before subscriptions or subsequent activation can fail.
    context.defer(data['cache'].close)
    context.defer(tasks.close)
    context.defer(workflow.close)
    context.subscribe('session.selected',lambda p:workflow.bind_session(p['game_id']))
    context.subscribe('session.invalidating',lambda _:workflow.invalidate_scope())
    context.subscribe('session.exited',lambda _:workflow.on_game_exit())
    context.subscribe('session.message',lambda p:workflow.on_message(p['message']))
    context.subscribe('translation.texts',lambda _:workflow.refresh())
    def changed(fields):
        if 'target_lang' in fields:
            workflow.invalidate_scope()
            data['cache'].set_target_language(settings.values['target_lang'])
        if (provider_connection_fields_changed(fields) or any(key in {
            'translation_engine','custom_openai_channels','plugins','source_lang','target_lang',
            'batch_prompt','temperature','keep_original_names','api_timeout_seconds'} for key in fields)):
            workflow.cancel_requests()
            tasks.cancel(reason='provider_changed')
    settings.changed.connect(changed)
    handlers = {
        'workbench':{
            'command.texts.open':lambda p:workflow.command_call('snapshot_open',p),
            'command.texts.read':lambda p:workflow.command_call('snapshot_read',p),
            'command.texts.close':lambda p:workflow.command_call('snapshot_close',p),
            'command.translations.apply':lambda p:workflow.command_call('apply',p),
            'changes.preview':lambda p:workflow.preview_changes(p),'changes.commit':lambda p:workflow.commit_changes(p),
            'scope':lambda _:workflow.scope(),'invalidate':lambda _:workflow.invalidate_scope(),
            'refresh':lambda _:workflow.refresh(),'cancel_requests':lambda _:workflow.cancel_requests(),
            'preview':lambda p:workflow.preview_changes(p['params'],owner=p['owner']),
            'commit':lambda p:workflow.commit_changes(p['params'],owner=p['owner']),
            'failures.clear':lambda p:failures.clear(**p)},
        'texts':{
            'texts.query':lambda p:data['cache'].query(**p),'texts.save':workflow.save_text,
            'texts.interface_name':workflow.set_interface_name,
            'texts.move_to_names':workflow.move_to_names,
            'texts.delete':workflow.delete_text,
            'texts.scope':lambda p:workflow.select_scope(p['game_id']),'texts.clear':workflow.clear_texts,
            'texts.retranslate':workflow.retranslate_entry,'characters.list':lambda p:data['cache'].characters.list(p['game_id']),
            'characters.update':lambda p:workflow.save_character(p),'characters.add':lambda p:workflow.save_character(p,add=True),
            'characters.delete':workflow.delete_character},
        'tasks':{
            'tasks.start':lambda p:workflow.start_task(p['kind'],p.get('options',{})),
            'tasks.get':lambda _:tasks.snapshot(),'tasks.cancel':lambda _:tasks.cancel(),
            'tasks.failures':lambda _:workflow.task_failures(),
            'plugin_call':lambda p:tasks.plugin_call(p['method'],p['params'],plugin_id=p['plugin_id'],panel_id=p['panel_id'])}}
    for name, methods in handlers.items(): context.provide(name,methods)
    host.components.update(workbench=workflow,tasks=tasks,translation_failures=failures)
