import json
import queue

class Plugin:
    def activate(self, context):
        self.count=0
        events=queue.Queue()
        stream=(context.data_dir/'messages.jsonl').open('a',encoding='utf-8')
        context.defer(stream.close)
        context.subscribe('session.message',events.put)
        def record(task):
            while not task.cancelled:
                try:message=events.get(timeout=.1)
                except queue.Empty:continue
                stream.write(json.dumps(message,ensure_ascii=False)+'\n');stream.flush()
                self.count+=1
        context.spawn(record,name='session-event-recorder')
    def run(self, command_id, context):return {'recorded':self.count}
