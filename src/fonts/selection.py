"""Apply prepared font descriptors to a renderer's shaping fragments."""
from renpylens_semantics.font_coverage import font_excludes


def font_segments(text, candidates, fragments, covers):
    if not candidates:
        return []
    exclusions = [(frozenset(row['exclude']), tuple(row.get('exclude_name_prefixes', ())))
                  for row in candidates]
    last = len(candidates) - 1
    result = []
    for fragment, (start, end) in enumerate(fragments):
        piece = text[start:end]
        selected = next((index for index, (excluded, prefixes) in enumerate(exclusions)
                         if not any(font_excludes(char, excluded, prefixes) for char in piece)
                         and covers(index, fragment, piece)), last)
        identity = candidates[selected]['id']
        if result and result[-1]['identity'] == identity:
            result[-1]['end'] = end
        else:
            result.append(dict(start=start,end=end,candidate=selected,identity=identity))
    return result
