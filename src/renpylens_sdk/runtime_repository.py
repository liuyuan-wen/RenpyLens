"""Host repository operations for rendering and automatic name collection."""
from .contracts import ServiceError
from .render_payload import decode_render_rows
from .repository import RepositoryClient as PublicRepositoryClient, clients as public_clients


class RuntimeRepositoryClient(PublicRepositoryClient):
    _name_policy = ''

    def bind_session(self, game_id, *, preload=False):
        """Mirror the session's selection, including deselection, on this handle."""
        # Only the session owner registers installations and migrates legacy files.
        self.set_game('', game_id=game_id, register=False, preload=preload and bool(game_id))

    @property
    def name_policy(self):
        return self._name_policy

    @name_policy.setter
    def name_policy(self, value):
        self.service.call('texts.set_runtime_policy', {**self.bound, 'policy': value})
        self._name_policy = value

    def fork(self, target_lang):
        child = super().fork(target_lang)
        child._name_policy = self._name_policy
        return child

    def render_rows(self, graph_id, ids=None):
        params = {**self.bound, 'graph_id': graph_id}
        if ids is None:
            try:
                encoded = self.service.call('texts.render_rows_encoded', params)
            except ServiceError as error:
                if error.code != 'UNKNOWN_METHOD':
                    raise
            else:
                return decode_render_rows(encoded)
        else:
            params['ids'] = ids
        return self.service.call('texts.render_rows', params)

    def commit_names(self, entries, updates, snapshot, *, scope, valid=lambda: True,
                     collect_name_translations=True):
        if not valid():
            return False
        return self.service.call('texts.commit_names', {
            **self.bound, 'entries': entries, 'updates': updates, 'snapshot': snapshot,
            'scope': list(scope), 'collect_name_translations': collect_name_translations,
        })


def clients(context, target_lang):
    return public_clients(context, target_lang, repository_class=RuntimeRepositoryClient)
