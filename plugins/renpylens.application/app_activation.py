def application(context, host):
    from .application import ApplicationServices
    from core.service_clients.settings import SettingsClient
    from renpylens_sdk.runtime_repository import clients
    from core.service_clients.gameplay_client import SessionClient, LiveClient
    from core.service_clients.workflow_clients import TasksClient, WorkbenchClient, OverlayClient, OcrClient
    from renpylens_sdk.ports import JsonPort
    from core import session
    data = clients(context,host.config['target_lang'])
    application = ApplicationServices(SettingsClient(context),data=data,session=SessionClient(context),
        translation=LiveClient(context),tasks=TasksClient(context),workbench=WorkbenchClient(context,data['cache']),
        overlay=OverlayClient(context),ocr=OcrClient(context),providers=JsonPort(context.require('translation')),
        kernel=host.kernel,publish=host.publish,host_call=host.host_call)
    # The provider catalog has the same name as its public desktop command.
    application.providers.list = lambda:context.require('translation').call('translation.providers',{})
    host.application = application
    context.defer(data['cache'].close)
    context.subscribe('session.status',lambda p:application._set_status(p['key'],**p['params']))
    def selected(_):
        game = application.session.state.target
        if game:
            from dataclasses import asdict
            application.cache.set_game(game.exe_path,game_id=game.cache_id,register=False,preload=False)
        host.registry.game_id = application.cache.game_id
    context.subscribe('session.selected',selected)
    application.settings.changed.connect(lambda fields:application.cache.set_target_language(application.config['target_lang']) if 'target_lang' in fields else None)
    context.provide('application',{'state.get':lambda _:application.initial_state(),
        'diagnostics.snapshot':lambda _:application.diagnostics_snapshot(),
        'updates.check':lambda _:application.check_updates(),
        'instance.prepare':lambda p:session.prepare(application,p.get('view')),
        'session.restore':lambda _:session.restore(application)})
