"""Semantic visible-text state, independent of overlay markup and prefetch."""
from copy import deepcopy
import uuid


class CurrentText:
    def __init__(self, emit):self.emit,self.value,self.sequence=emit,{},0
    def update(self, *, game_id='', session_id='', source='', translation='', speaker='',
               kind='dialogue',state='pending',reason='update',choices=None,target_lang='',origin='translation'):
        if reason=='advance' or not self.value:display_id=uuid.uuid4().hex
        else:display_id=self.value['display_id']
        payload={'game_id':game_id,'session_id':session_id,'display_id':display_id,
            'source':source,'translation':translation,'speaker':speaker,'kind':kind,'state':state,
            'reason':reason,'choices':choices or [],'target_lang':target_lang,'origin':origin}
        old={key:value for key,value in self.value.items() if key!='sequence'}
        if payload==old:return
        self.sequence+=1
        self.value={**payload,'sequence':self.sequence}
        self.emit(deepcopy(self.value))
