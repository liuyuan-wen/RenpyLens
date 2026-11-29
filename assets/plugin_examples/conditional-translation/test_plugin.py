from types import SimpleNamespace
from renpylens_sdk import TextEntry
from renpylens_sdk.translation_types import BatchResult
from renpylens_sdk.testing import PluginTestCase
class TestRouting(PluginTestCase):
    def test_routes_short_and_long_sentences(self):
        context=self.context(metadata={'inputs':{'short_provider':'fast','long_provider':'ai','threshold':20}})
        calls=[]
        context.texts=SimpleNamespace(iter_entries=lambda *args,**kwargs:iter([[TextEntry('one','A short sentence.'),TextEntry('two','A considerably longer sentence for testing.')]]))
        def translate(request,provider_id):calls.append(provider_id);return BatchResult(['translated'])
        context.translations=SimpleNamespace(translate_batch=translate,apply=lambda updates:{'written':len(updates)})
        plugin=self.activate(context)
        self.assertEqual(plugin.run('run',context)['written'],2)
        self.assertEqual(calls,['fast','ai'])
