"""Project only displayed speakers and their observed dialogue."""
from .agent_queries import ReadQueries


WINDOW = 100  # Maximum E1 session.history request.


def register_characters(bridge, host, observation):
    queries = ReadQueries(bridge, host, observation)

    def observed(params):
        epoch = observation.session_ref
        reference = queries.session_reference()
        history = queries.session_history({'limit': WINDOW})
        current = observation.current()
        rows = history['items']
        complete = history.get('complete') is True and len(rows) < WINDOW
        lines = [(row.get('speaker'), row['source']) for row in rows]
        latest = (current.get('speaker'), current.get('source'))
        if latest[1] is not None and (not lines or lines[-1] != latest):
            lines.append(latest)

        query = params.get('query', '').casefold()
        limit = min(params.get('limit', 50), 50)
        groups = {}
        seen = False
        for speaker, source in reversed(lines):
            if not speaker or not speaker.strip():
                continue
            seen = True
            if query not in speaker.casefold():
                continue
            if len(speaker) > 512 or (speaker not in groups and len(groups) >= limit):
                complete = False
                continue
            group = groups.setdefault(speaker, dict(name=speaker, observations=0, evidence=[]))
            group['observations'] += 1
            if len(group['evidence']) < 3:
                group['evidence'].append({'source': source[:256]})

        ref = queries.session_reference()
        if history['status'] == 'stale' or observation.session_ref != epoch or ref != reference:
            return dict(status='stale', session_ref=ref, complete=False, characters=[])
        if not seen:
            return dict(status='not_observed', session_ref=ref, complete=False, characters=[])
        return dict(status='available', session_ref=ref, complete=complete,
                    characters=list(groups.values()))

    return bridge.register('characters.observed', observed)
