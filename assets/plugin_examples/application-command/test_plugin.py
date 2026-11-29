from renpylens_sdk.testing import PluginTestCase
class TestCommand(PluginTestCase):
    def test_without_game(self):
        context=self.context()
        plugin=self.activate(context)
        self.assertEqual(plugin.run('run',context)['message'],'Hello from my plugin')
        self.assertEqual(context.game_id,'')
        self.assertTrue((context.data_dir/'note.txt').is_file())
