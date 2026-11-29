"""RPG Maker MV/MZ tools; no application implementation imports."""
from renpylens_sdk.game_plugin import GameExtensionPlugin
from renpylens_sdk.contracts import ServiceError

FEATURES = ('textVisibility','textSpeed','messageOpacity','autoAdvance','dialogueRollback','saveAnywhere',
            'moveSpeed','through','encounters','battleVictory','gold','gallery')
SHORTCUTS = {'dialogue_rollback':'Ctrl+Z','save_anywhere':'Ctrl+S','move_speed':'G',
             'through':'H','encounters':'N','battle_victory':'K'}


class Plugin(GameExtensionPlugin):
    engines = ('rpgmaker_mv','rpgmaker_mz')

    def options(self, values):
        enabled = values.get('enabled',True)
        visibility = {key:values.get(key,False) for key in ('hide_name','hide_dialogue')}
        features = values.get('features',{})
        if type(enabled) is not bool or any(type(flag) is not bool for flag in visibility.values()) or not isinstance(features,dict) or set(features)-set(FEATURES) or any(type(flag) is not bool for flag in features.values()):
            raise ServiceError('INVALID_VALUE','Invalid RPGM tool options')
        return {'enabled':enabled,'features':{name:features.get(name,True) for name in FEATURES},**visibility}

    def on_game_event(self, name, payload):
        if name == 'tools_visibility':
            self.update(self.loaded_game_id,lambda old:{**old,payload['field']:payload['value']})

    def payload(self, game_id, config):
        options = self.options(config.get('games',{}).get(game_id,{}))
        options['locale'] = self.settings.call('locale.get',{})['locale']
        bindings=self.context.config.shortcuts()
        return {'options':options,'shortcuts':{'rpgmaker_'+name:bindings.get(name,default) for name,default in SHORTCUTS.items()}}

    def run(self, command_id, context):
        self.reconcile()
        if not self.handle: raise ServiceError('HOOK_NOT_READY','Connect an RPG Maker MV/MZ game')
        return self.extension.call('call',{'handle':self.handle,'method':'action','params':{'command':command_id}})
