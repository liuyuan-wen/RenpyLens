"""Screen recognition and preview sessions are a replaceable workflow plugin."""
import threading
from .ocr_service import OcrService
from core.service_clients.settings import SettingsClient
from renpylens_sdk.recognition import RecognitionClient
from core.service_clients.workflow_clients import OverlayClient
from request_policy import AdmissionState
from renpylens_sdk.contracts import call_identity, ServiceError


def activate(context, host):
    settings = SettingsClient(context)
    workflow = OcrService(config=settings.values,lock=threading.RLock(),
        overlay=OverlayClient(context),publish=host.publish or (lambda *_:None),
        admission=AdmissionState(),host_call=host.host_call or (lambda *_:None),
        plugin_registry=host.registry,batch_service=context.require('translation.batch'),
        recognizer=RecognitionClient(context.require('ocr.recognition'),context.require('kernel.resources')))
    context.defer(workflow.close)
    from core.builtin_access import watch_daily_quota
    watch_daily_quota(context,workflow.set_daily_quota)
    settings.changed.connect(workflow.settings_changed)
    context.subscribe('overlay.disconnected',lambda _:workflow.stop())
    def emit(name,payload):
        (host.publish or (lambda *_:None))(name,payload)
        if name == 'ocr': context.emit('ocr.state',{'active':payload['active'],'owns_pane':workflow.owns_pane})
    workflow.publish = emit
    def private(handler):
        def call(params):
            identity = call_identity.get()
            if identity is None or identity.plugin_id != 'kernel.gateway':
                raise ServiceError('FORBIDDEN','OCR desktop images and results are private')
            return handler(params)
        return call
    def clear_preview(_):
        workflow.preview.clear()
        return workflow.preview.snapshot(False)
    handlers = {
        'ocr.status':lambda _:workflow.snapshot(),'ocr.result':lambda p:workflow.result_snapshot(p.get('include_image',False)),'ocr.start':lambda p:workflow.start(p.get('automatic',False)),
        'ocr.control':lambda p:workflow.control(p['action']),'ocr.models':lambda p:workflow.prepare_models(p.get('cancel',False),p.get('verify',False)),
        'ocr.vision_models':lambda _:workflow.recognizer.list_models(workflow.recognition_settings()),
        'ocr.preview.input':lambda p:workflow.preview.input(p['source']),'ocr.preview.status':lambda p:workflow.preview.snapshot(p.get('include_images',False)),
        'ocr.preview.process':lambda _:workflow.preview.process(),'ocr.preview.recognize':lambda _:workflow.preview.run(),
        'ocr.preview.translate':lambda _:workflow.preview.run(True),'ocr.preview.cancel':lambda _:workflow.preview.stop(),
        'ocr.preview.clear':clear_preview,'update_entry':lambda p:workflow.update_entry(p['entry']),
        'region':workflow.set_region,'capture_error':workflow.capture_error,'frame':workflow.submit,
        'invalidate_frame':workflow.invalidate_frame}
    for name in handlers.keys()-{'ocr.preview.clear'}:
        if name == 'ocr.result' or name.startswith('ocr.preview.'):
            handlers[name] = private(handlers[name])
    context.provide('ocr',handlers)
    host.components['ocr'] = workflow
