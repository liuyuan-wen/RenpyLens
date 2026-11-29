import json
class Plugin:
    def activate(self, context):
        self.context=context
        self.spoken=set()
        context.session.subscribe_text(self.receive)

    def receive(self, text):
        # A TTS adapter could enqueue speech here. Do not speak stream fragments or refreshes twice.
        identity=(text['session_id'],text['display_id'])
        if text['state']!='complete' or not text['source'] or identity in self.spoken:return
        self.spoken.add(identity)
        if len(self.spoken)>1000:self.spoken={identity}
        with (self.context.data_dir/'current.jsonl').open('a',encoding='utf-8') as output:
            output.write(json.dumps(text,ensure_ascii=False)+'\n')
