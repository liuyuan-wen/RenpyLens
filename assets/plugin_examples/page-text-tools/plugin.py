from renpylens_sdk import TranslationResult

class Plugin:
    def run(self, command_id, context):
        totals = {'written': 0, 'skipped': 0, 'rejected': 0}
        for batch in context.texts.iter_entries('cached'):
            results=[TranslationResult(row.id,row.translation.strip(),row.source) for row in batch if row.translation]
            if results:
                counts=context.translations.apply(results,mode='replace_machine')
                for key in totals:totals[key]+=counts[key]
            context.progress(sum(totals.values()),0,'Processed texts')
        return totals
