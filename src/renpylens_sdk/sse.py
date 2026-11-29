"""Decode SSE data fields, including the final event at end of the response."""


def data_events(lines):
    fields = []
    for line in lines:
        if not line:
            if fields:
                yield '\n'.join(fields)
                fields = []
        elif line.startswith('data:'):
            fields.append(line[5:].lstrip(' '))
    if fields:
        yield '\n'.join(fields)
