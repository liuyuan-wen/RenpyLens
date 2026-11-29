class Plugin:
    def activate(self, context):
        self.context = context
        context.provide('library.media.source', {'info': self.info, 'search': self.search, 'fetch': self.fetch})

    def info(self, params):
        return {'id':self.context.plugin_id, 'name':'HTTP artwork source'}

    def request(self, suffix, **params):
        endpoint = self.context.config.get()['endpoint'].rstrip('/')
        return self.context.http.get(endpoint + suffix, params=params).json()

    def match(self, row):
        return {'provider':self.context.plugin_id, 'external_id':str(row['id']),
                'title':row['title'], 'aliases':row.get('aliases',[]),
                'developers':row.get('developers',[]), 'url':row['url'], 'confirmed':False}

    def search(self, params):
        return [self.match(row) for row in self.request('/search', query=params['query'])]

    def fetch(self, params):
        row=self.request('/entry', id=params['external_id'])
        return {'match':self.match(row), 'items':row.get('images',[]), 'linked_steam':[]}
