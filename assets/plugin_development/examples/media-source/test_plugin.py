import httpx
from renpylens_sdk.testing import PluginTestCase, HttpMock
class TestSource(PluginTestCase):
    def test_search_and_fetch(self):
        context=self.context()
        row={'id':'entry-a','title':'Game','url':'https://example.test/game','images':[]}
        def respond(request):return httpx.Response(200,json=[row] if request.url.path.endswith('search') else row)
        context.http=HttpMock(respond);self.addCleanup(context.http.close)
        plugin=self.activate(context)
        matches=plugin.search({'query':'Game'})
        self.assertEqual(matches[0]['external_id'],'entry-a')
        self.assertEqual(plugin.fetch({'external_id':'entry-a'})['items'],[])
