from renpylens_sdk import TranslationResult
from renpylens_sdk.translation_types import BatchRequest

class Plugin:
    def run(self, command_id, context):
        written=0
        # The command owns a fixed repository snapshot. Manual translations are preserved.
        for rows in context.texts.iter_entries('cached', batch_size=100):
            for long in (False, True):
                selected=[row for row in rows if not row.translation and
                          (len(row.source)>=context.inputs['threshold'])==long]
                if not selected:continue
                provider=context.inputs['long_provider' if long else 'short_provider']
                request=BatchRequest.from_texts([row.source for row in selected],
                    source_lang=context.source_lang,target_lang=context.target_lang,game_title=context.game_title,
                    ids=[row.id for row in selected], characters=[row.character for row in selected],
                    typographies=[row.typography for row in selected])
                result=context.translations.translate_batch(request,provider_id=provider)
                updates=[TranslationResult(row.id,value,row.source,style_spans=result.style_spans.get(index,[])) for index,(row,value) in
                         enumerate(zip(selected,result.translations)) if value and index not in result.failures and index not in result.pending]
                if updates:written+=context.translations.apply(updates)['written']
                if result.error:context.log(str(result.error),'WARNING')
            context.progress(written,0,'Translated')
        return {'written':written}
