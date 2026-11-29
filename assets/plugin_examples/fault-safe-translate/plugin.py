from renpylens_sdk import TranslationResult
from renpylens_sdk.translation_types import BatchRequest

class Plugin:
    def run(self, command_id, context):
        written=0
        with context.texts.open(context.game_id,context.target_lang) as texts, context.translations.open(context.inputs['provider']) as translator:
            for batch in texts.iter_entries(batch_size=100):
                versions={row['id']:row['version'] for row in batch}
                request=BatchRequest.from_texts([row['source'] for row in batch],source_lang=context.source_lang,
                    target_lang=context.target_lang,game_title=context.game_title,characters=[row['character'] for row in batch],
                    ids=[row['id'] for row in batch],typographies=[row.get('typography',{}) for row in batch])
                result=translator.translate_batch(request)
                accepted=[TranslationResult(row['id'],value,row['source'],style_spans=result.style_spans.get(index,[])) for index,(row,value) in enumerate(zip(batch,result.translations))
                    if value and index not in result.failures and index not in result.pending]
                written+=texts.apply(accepted,expected_versions=versions)['written']
                context.progress(written,0,'Saved translations')
        return {'written':written}
