"""Small business clients backed by host-owned services, with no host imports."""
import time
from copy import deepcopy
from .contracts import ServiceError


class ConfigurationClient:
    def __init__(self, context, game_id=None): self.context,self.game_id=context,game_id
    def _params(self): return {'game_id':self.game_id} if self.game_id else {}
    def snapshot(self): return self.context.require('plugin.config').call('get',self._params())
    def get(self): return self.snapshot()['values']
    def shortcuts(self): return self.context.require('plugin.config').call('shortcuts',{})
    def patch(self, fields, *, expected_revision=None):
        params={**self._params(),'fields':fields}
        if expected_revision is not None:params['expected_revision']=expected_revision
        return self.context.require('plugin.config').call('patch',params)['values']
    def for_game(self, game_id):
        if not game_id:raise ValueError('A game ID is required')
        return ConfigurationClient(self.context,game_id)
    def update(self, transform):
        for attempt in range(3):
            snapshot=self.snapshot()
            fields=transform(deepcopy(snapshot['values']))
            try:return self.patch(fields,expected_revision=snapshot['revision'])
            except ServiceError as error:
                if error.code!='CONFIG_CONFLICT' or attempt==2:raise
    def subscribe(self, callback):
        def changed(event):
            if event['plugin_id']==self.context.plugin_id and event['game_id']==(self.game_id or ''):
                callback(self.get())
        return self.context.subscribe('plugin.config.changed',changed)


class SessionClient:
    def __init__(self, context): self.context=context
    def snapshot(self): return self.context.require('plugin.session').call('snapshot',{})
    def games(self): return self.context.require('plugin.session').call('games',{})
    def subscribe_text(self, callback): return self.context.subscribe('session.text',callback)


class TaskHandle:
    def __init__(self, context, snapshot): self.context,self.id=context,snapshot['id']
    def snapshot(self): return self.context.require('plugin.tasks').call('get',{'task_id':self.id})
    def cancel(self): return self.context.require('plugin.tasks').call('cancel',{'task_id':self.id})
    def wait(self, timeout=None):
        deadline=time.monotonic()+timeout if timeout is not None else None
        while True:
            self.context.check_cancelled()
            state=self.snapshot()
            if state['state'] not in ('running','cancelling'):return state
            if deadline is not None and time.monotonic()>=deadline:raise TimeoutError('Plugin task is still running')
            time.sleep(.05)


class TasksClient:
    def __init__(self, context): self.context=context
    def run(self, command_id, *, inputs=None, game_id=None, target_lang=None, sources=None):
        scope={}
        for key,value in (('game_id',game_id),('target_lang',target_lang),('sources',sources)):
            if value is not None:scope[key]=value
        return TaskHandle(self.context,self.context.require('plugin.tasks').call('run',{
            'command_id':command_id,'inputs':inputs or {},'context':scope}))
    def get(self, task_id): return TaskHandle(self.context,{'id':task_id})


class InteractionClient:
    def __init__(self, context): self.context=context
    def choose_file(self, *, save=False, title='', filter=''):
        return self.context.require('plugin.ui').call('choose_file',{'save':save,'title':title,'filter':filter})
    def progress(self, done, total=0, message=''): return self.context.progress(done,total,message)
