"""Restricted host resource execution for frozen native font plans. No Qt."""
import hashlib
import hmac
import json
import secrets
from fonts.store import catalog, required_characters
from fonts.presentation import observed_font
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.font_adaptation import checked_font_facts, checked_font_segments


class FontPlanService:
    def __init__(self, policy, store, config, session):
        self.policy,self.store,self.config,self.session = policy,store,config,session
        self.secret = secrets.token_bytes(32)

    def scope(self, game_id):
        config,state = self.config(),self.session()
        return dict(provider=self.policy.revision,session=state['session_id'],game=state.get('target'),
            config={key:config.get(key) for key in ('target_lang','font_adaptation','font_family','font_size','font_bold')},
            rows=self.store.game_fonts(game_id))

    def ready(self):
        return {identity:self.store.ready(identity) for identity in catalog()['assets']}

    def stamp(self, value):
        encoded = json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False)
        return hmac.new(self.secret,encoded.encode('utf-8'),hashlib.sha256).hexdigest()+':'+encoded

    def unstamp(self, stamp):
        signature,encoded = stamp.split(':',1)
        if not hmac.compare_digest(signature,hmac.new(self.secret,encoded.encode('utf-8'),hashlib.sha256).hexdigest()):
            raise ServiceError('INVALID_ARGUMENT','Invalid font plan')
        value = json.loads(encoded)
        if value['scope'] != self.scope(value['game_id']) or not self.policy.available:
            raise ServiceError('CANCELLED','Font plan scope changed')
        return value

    def candidates(self, params, *, check=False):
        game_id = params.get('game_id','')
        scope,token = self.scope(game_id),self.policy.capture()
        if check:
            text = required_characters(params['target_lang'])
            request = dict(text=text,category=params.get('category','sans'),target_lang=params['target_lang'],
                selected=dict(family=params['family'],style=params['style']))
        else:
            request = {key:params[key] for key in ('text','category','target_lang','reference','original','selected','group')}
            game = scope['game']
            if game and game.get('cache_id') == game_id and game.get('engine') != 'renpy':
                source = observed_font(request['reference'], game.get('content_dir', ''))
                if source:
                    request['reference'] = source
            if params.get('reusable'):
                request.update(text='',reusable=True)
        candidates = self.policy.call('render.candidates',dict(catalog=catalog(),ready=self.ready(),
            settings=scope['config']['font_adaptation'],rows=scope['rows'],**request),token=token)
        reusable = isinstance(candidates,dict)
        if reusable:
            deadline = candidates['expires_at']
            candidates = candidates['candidates']
        elif params.get('reusable'):
            # Older providers only return a plan for the input text.
            return dict(stamp='',candidates=candidates)
        # Candidate descriptors contain resource identities, never native paths.
        for row in candidates:
            if row['kind'] == 'asset':
                self.store.static_path(row['id'],row['weight'])
            elif row['kind'] == 'source':
                source = next((source for source in scope['rows'] if source['id']==row['id']),None)
                if source is None: raise ServiceError('INVALID_ARGUMENT','Unknown source font resource')
                self.store.prepare_source(source)
        if scope != self.scope(game_id) or not self.policy.current(token):
            raise ServiceError('CANCELLED','Font plan scope changed')
        if reusable:
            return dict(stamp='',candidates=candidates,expires_at=deadline)
        text = request['text']
        return dict(stamp=self.stamp(dict(scope=scope,game_id=game_id,candidates=candidates,text=text,check=check)),
            candidates=candidates,**({'text':text} if check else {}))

    def finish(self, params, *, check=False):
        value = self.unstamp(params['stamp'])
        facts = params['facts']
        if (value['check'] != check or facts['candidates'] != value['candidates'] or facts['text'] != value['text']):
            raise ServiceError('INVALID_ARGUMENT','Font facts do not match the prepared plan')
        checked_font_facts(facts,check=check)
        token = self.policy.capture()
        result = self.policy.call('render.check' if check else 'render.segments',facts,token=token)
        self.unstamp(params['stamp'])
        if not check: checked_font_segments(result,facts)
        return result
