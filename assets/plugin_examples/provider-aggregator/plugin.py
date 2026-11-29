from renpylens_sdk import TranslationResult
from renpylens_sdk.translation_types import BatchRequest
from renpylens_sdk.contracts import ServiceError

class Plugin:
    def translate_batch(self, entries, context):
        request=BatchRequest.from_texts([entry.source for entry in entries],source_lang=context.source_lang,
            target_lang=context.target_lang,game_title=context.game_title,characters=[entry.character for entry in entries],
            ids=[entry.id for entry in entries], history=context.history, histories=context.histories or None,
            typographies=[entry.typography for entry in entries], token_values=[entry.token_values for entry in entries],
            extract_names=context.extract_names,
            collect_name_translations=context.collect_name_translations, entity_protocol=context.entity_protocol)
        values={}
        names={}
        styles={}
        last_error=None
        for provider in (value.strip() for value in context.settings['providers'].split(',') if value.strip()):
            context.check_cancelled()
            try:result=context.translations.translate_batch(request,provider_id=provider)
            except ServiceError as error:
                if error.code=='CANCELLED':raise
                last_error=error
                continue
            if result.error:last_error=result.error
            for index,value in enumerate(result.translations):
                if value and index not in result.failures and index not in result.pending and index not in values:
                    values[index]=value
                    names[index]=[update for update in result.name_updates if update.index==index]
                    styles[index]=result.style_spans.get(index,[])
            if len(values)==len(entries):break
        if not values and last_error:raise last_error
        return [TranslationResult(entries[index].id,value,entries[index].source,names.get(index,[]),styles.get(index,[])) for index,value in sorted(values.items())]
