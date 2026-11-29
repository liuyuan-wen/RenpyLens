"""Ren'Py tool controller using only the public plugin SDK."""
import json
from renpylens_sdk.game_plugin import GameExtensionPlugin
from renpylens_sdk.contracts import ServiceError


class Plugin(GameExtensionPlugin):
    engines = ('renpy',)

    def options(self, values):
        enabled, opacity = values.get('enabled', True), values.get('dialogue_opacity', 100)
        speed = values.get('auto_advance_speed', 50)
        visibility = {key:values.get(key, False) for key in ('hide_name','hide_dialogue')}
        features = {'gallery':True,'dialogue_opacity':True,'auto_advance':True,'text_visibility':True, **values.get('features', {})}
        if (type(enabled) is not bool or type(opacity) is not int or not 0 <= opacity <= 100 or
            type(speed) is not int or not 0 <= speed <= 100 or any(type(flag) is not bool for flag in visibility.values()) or
            set(features) != {'gallery','dialogue_opacity','auto_advance','text_visibility'} or any(type(flag) is not bool for flag in features.values())):
            raise ServiceError('INVALID_VALUE','Invalid Ren\u2019Py tool options')
        return {'enabled':enabled,'dialogue_opacity':opacity,'auto_advance_speed':speed,'features':features,**visibility}

    def payload(self, game_id, config):
        saved = self.options(config.get('games', {}).get(game_id, {}))
        locale = self.settings.call('locale.get', {})['locale']
        path = self.context.resource_dir/'locales'/(locale+'.json')
        if not path.is_file(): path = self.context.resource_dir/'locales/en_US.json'
        messages = json.loads(path.read_text(encoding='utf-8'))
        labels = {key:messages['renpy_tools.'+key] for key in (
            'title','unlock','restore','opacity','opacity_button','reset','gallery_partial',
            'gallery_unsupported','opacity_unsupported','failed','gallery_unlocked','gallery_restored',
            'auto_advance_button','auto_advance_speed','auto_advance_on','auto_advance_off','hide_name','hide_dialogue')}
        return {'options':{'enabled':saved['enabled'],'features':saved['features'],'opacity':saved['dialogue_opacity'],
                           'auto_advance_speed':saved['auto_advance_speed'],'hide_name':saved['hide_name'],
                           'hide_dialogue':saved['hide_dialogue'],'locale':locale},'labels':labels}

    def register_services(self, context):
        context.provide('renpy.tools', {
            'renpy.tools.status':lambda p:self.legacy_status(p['game_id'], query=True),
            'renpy.tools.gallery':lambda p:self.operate(p['game_id'],'gallery',{'enabled':p['enabled']}),
            'renpy.tools.opacity':lambda p:self.operate(p['game_id'],'opacity',{'value':p['value']}),
        })

    def legacy_status(self, game_id, query=False):
        state = self.status()
        if (state['game'] or {}).get('cache_id') != game_id: raise ServiceError('STALE_SCOPE','The selected game changed')
        if query and state['connection'] == 'ready':
            self.reconcile()
            self.runtime = self.extension.call('call',{'handle':self.handle,'method':'status','params':{}})
            state = self.status()
        runtime, options = state['runtime'], state['options']
        return {'game_id':game_id,'supported':state['supported'],'connection':state['connection'],
            'opacity':options['dialogue_opacity'],'applied_opacity':runtime.get('opacity'),
            'opacity_state':runtime.get('opacity_state','pending' if options['dialogue_opacity'] != 100 else 'original'),
            'error':'','gallery':runtime.get('gallery',{'enabled':False,'support':'unknown','entries':0,'adapted':0,'skipped':0})}

    def operate(self, game_id, method, params):
        self.legacy_status(game_id)
        self.reconcile()
        if not self.handle:
            state = self.status()
            raise ServiceError('HOOK_UPDATE_REQUIRED' if state['connection'] == 'legacy' else 'HOOK_NOT_READY','Connect the current game Hook')
        self.runtime = self.extension.call('call',{'handle':self.handle,'method':method,'params':params})
        return self.legacy_status(game_id)

    def on_game_event(self, name, payload):
        if payload.get('state'): self.runtime = payload['state']
        if name == 'renpy_tools_setting':
            self.update(self.loaded_game_id,lambda old:{**old,'dialogue_opacity':payload['value']})
        elif name == 'renpy_tools_auto_speed':
            self.update(self.loaded_game_id,lambda old:{**old,'auto_advance_speed':payload['value']})
        elif name == 'renpy_tools_visibility':
            self.update(self.loaded_game_id,lambda old:{**old,payload['field']:payload['value']})

    def on_closed(self, result):
        if result and self.loaded_game_id:
            configuration = result['configuration']
            self.update(self.loaded_game_id,lambda old:{**old,'dialogue_opacity':configuration['opacity'],
                'auto_advance_speed':configuration['auto_advance_speed'],
                'hide_name':configuration.get('hide_name',False),'hide_dialogue':configuration.get('hide_dialogue',False)})
