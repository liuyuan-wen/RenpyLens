from renpylens_sdk.testing import PluginTestCase
class TestEvents(PluginTestCase):
    def test_partial_and_refresh_are_not_duplicates(self):
        context=self.context();self.activate(context)
        text={'game_id':'game','session_id':'session','display_id':'display','sequence':1,'source':'Hello','translation':'','speaker':'Mara','kind':'dialogue','state':'partial','reason':'update','choices':[],'target_lang':'Chinese','origin':'stream'}
        context.event('session.text',text)
        path=context.data_dir/'current.jsonl';self.assertFalse(path.exists())
        text.update(state='complete',translation='你好',origin='translation',sequence=2)
        context.event('session.text',text)
        text.update(reason='refresh',origin='refresh',sequence=3)
        context.event('session.text',text)
        self.assertEqual(len(path.read_text('utf-8').splitlines()),1)
