"""Shared validation and accounting for protected translation writes."""
from .translation_quality import validate_translation
from .typography import checked_spans


def apply_results(results, *, lookup, commit, mode='fill_missing'):
    if mode not in {'fill_missing','replace_machine'}: raise ValueError('Unknown write mode')
    if len(results)>2000: raise ValueError('Write at most 2000 entries per request')
    accepted, seen, rejected = [], set(), 0
    for result in results:
        row = lookup(result)
        if row is None or row['id'] in seen or (result.get('source') and result['source']!=row['source']):
            rejected += 1
            continue
        seen.add(row['id'])
        quality = validate_translation(row['source'],result.get('translation',''))
        if not quality.valid:
            rejected += 1
            continue
        raw = result.get('translation','')
        shift = len(raw)-len(raw.lstrip())
        spans = [{**span,'start':span['start']-shift,'end':span['end']-shift}
                 for span in checked_spans(raw,result.get('style_spans',[]))] if raw.strip()==quality.text else []
        accepted.append({**row,'translation':quality.text,'style_spans':checked_spans(quality.text,spans)})
    changed=commit(accepted, mode=='replace_machine')
    return {'written':len(changed),'skipped':len(accepted)-len(changed),'rejected':rejected}
