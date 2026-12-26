"""One batch orchestration path for numbered models and structured plugin providers."""
from concurrent.futures import CancelledError
from core.game_submission import PAUSED
from dataclasses import replace
from typing import Protocol
import re
import uuid
from core import logging as journal
from request_policy import RequestPolicy, recovery_reasoning, translation_error_kind
from renpylens_sdk.translation_types import BatchRequest, BatchResult, TranslationHistoryEntry
from renpylens_sdk.translation_quality import collapsed_batch_indices, validate_translation
from renpylens_sdk.names import checked_name_updates, checked_batch_name_updates
from renpylens_sdk.typography import encode_styles, decode_styles, checked_spans, slice_typography, single_line, strip_styles
from translation_stream import TranslationProgress


MAX_BATCH_SOURCE_CHARS = 6000
MAX_SINGLE_ITEM_CHARS = 6000
SINGLE_ITEM_CHUNK_CHARS = 4000

_PROTECTED_TOKEN = re.compile(r'⟦RL_[^⟧]*⟧')
_CHUNK_BOUNDARIES = (
    re.compile(r'(?:\r?\n){2,}'),
    re.compile(r'[\r\n]'),
    re.compile(r'''[。！？.!?][」』”’"']*'''),
    re.compile(r'\s+'),
)


def single_item_chunks(text):
    '''Keep boundary whitespace verbatim outside the provider's trimmed response.'''
    start = 0
    while start < len(text):
        end = min(start + SINGLE_ITEM_CHUNK_CHARS, len(text))
        if end < len(text):
            for pattern in _CHUNK_BOUNDARIES:
                matches = list(pattern.finditer(text, start, end))
                if matches:
                    end = matches[-1].end()
                    break
            opening = text.rfind('⟦', start, end)
            if opening >= start and (token := _PROTECTED_TOKEN.match(text, opening)) and token.end() > end:
                end = opening if opening > start else token.end()
                if end - start > SINGLE_ITEM_CHUNK_CHARS:
                    raise ValueError('Protected token exceeds chunk budget')
        chunk = text[start:end].rstrip()
        while end < len(text) and text[end].isspace():
            end += 1
        yield chunk, text[start + len(chunk):end]
        start = end


class RequestItems(dict):
    """Provider-local numbered values and optional metadata from the same response."""
    def __init__(self, values, name_updates=(), style_spans=None):
        super().__init__(values)
        self.name_updates = list(name_updates)
        self.style_spans = style_spans or {}
        self.speaker_translations = {}


class TranslationProvider(Protocol):
    policy: RequestPolicy
    last_timing: dict

    def translate_batch(self, request: BatchRequest, *, on_progress=None) -> BatchResult: ...
    def close(self): ...


class BatchTranslator:
    policy: RequestPolicy
    source_lang: str
    target_lang: str

    def _request_items(self, request: BatchRequest, *, on_progress=None) -> dict[int, str]:
        raise NotImplementedError

    def _request_chunks(self, request, projection_only):
        # Keep all values and metadata private until the entire entry passes.
        entry, = request.entries
        result = RequestItems({})
        parts, spans = [], []
        start = offset = 0
        for chunk, separator in single_item_chunks(entry.source):
            self.policy.check_cancelled()
            if not strip_styles(chunk).strip():
                parts.append(chunk)
                offset += len(chunk)
            else:
                typography = slice_typography(entry.typography, start, start + len(chunk))
                piece = replace(request, entries=(replace(entry, source=chunk, typography=typography),))
                with journal.scope(request_id=uuid.uuid4().hex, parent_request_id=journal.context_fields()['request_id']):
                    parsed = self._request_items(piece, on_progress=None)
                self.policy.check_cancelled()
                raw = parsed.get(1, '')
                value = raw.strip()
                if (not validate_translation(chunk, value).valid or
                        sorted(_PROTECTED_TOKEN.findall(chunk)) != sorted(_PROTECTED_TOKEN.findall(value))):
                    return RequestItems({})
                validation = replace(piece, extract_names=True) if projection_only else piece
                result.name_updates.extend(checked_name_updates(getattr(parsed, 'name_updates', ()), validation, {0}))
                speaker = getattr(parsed, 'speaker_translations', {}).get(1)
                if speaker:
                    result.speaker_translations.setdefault(1, speaker)
                shift = offset - (len(raw) - len(raw.lstrip()))
                for span in checked_spans(raw, getattr(parsed, 'style_spans', {}).get(0)):
                    spans.append({**span, 'start':span['start'] + shift, 'end':span['end'] + shift})
                parts.append(value)
                offset += len(value)
            parts.append(separator)
            offset += len(separator)
            start += len(chunk) + len(separator)
        result[1] = ''.join(parts)
        if spans:
            result.style_spans[0] = checked_spans(result[1], spans)
        return result

    def translate_batch(self, request: BatchRequest, *, on_progress=None) -> BatchResult:
        from renpylens_sdk.automatic_names import NamesPolicy
        names = self.policy.options.names_policy or NamesPolicy()
        config = getattr(self, 'config', {})
        history, histories = request.history, request.histories
        if not config.get('provide_history_translations', False) or config.get('history_count') == 0:
            history = self._source_only_history(history)
            if histories is not None:
                histories = tuple(self._source_only_history(rows) for rows in histories)
        with names.request() as enabled:
            collect = config.get('auto_collect_names', True) and enabled
            if self.policy.options.purpose == 'ocr':
                collect = False
            elif getattr(self, 'entity_protocol', 'legacy') == 'source-v1':
                request = replace(request, entity_protocol='source-v1', extract_names=True,
                                  collect_name_translations=True)
            return self._translate_names_batch(replace(request, extract_names=request.extract_names and collect,
                                                       history=history, histories=histories),
                on_progress=on_progress, names=names)

    @staticmethod
    def _source_only_history(rows):
        return tuple(replace(row, translation='') if row.translation else row for row in rows)

    def _translate_names_batch(self, request: BatchRequest, *, on_progress=None, names=None) -> BatchResult:
        self.policy.check_cancelled()
        if getattr(self, '_keep_names', False) and request.entity_protocol!='source-v1':
            request = replace(request, collect_name_translations=False)
        texts = [entry.source for entry in request.entries]
        characters = [entry.character for entry in request.entries]
        if request.histories is not None and len(request.histories) != len(texts):
            raise ValueError('History snapshots must match the batch length')
        if not texts:
            return BatchResult([])
        if any(character.get("screen_text") for character in characters):
            return self._translate_screen_batch(request, on_progress=on_progress)
        if request.histories is None and request.history:
            request = replace(request, histories=tuple(
                (*request.history, *(TranslationHistoryEntry(entry.source, character=entry.character)
                                    for entry in request.entries[:index]))
                for index in range(len(texts))))
        source_lang, target_lang, game_title = request.source_lang, request.target_lang, request.game_title
        sl, tl = source_lang or self.source_lang, target_lang or self.target_lang
        outcome = BatchResult([""] * len(texts), pending=set(range(len(texts))))
        delivered = set()
        work = []
        keep_person_names = request.entity_protocol == 'source-v1' and getattr(self, '_keep_names', False)
        projection_only = keep_person_names and not request.extract_names

        def normalized_updates(accepted):
            validation = replace(request, extract_names=True) if projection_only else request
            updates = checked_batch_name_updates(outcome.name_updates, validation, accepted)
            return names.normalize(updates, request, accepted) if request.extract_names and updates else updates

        def project(index, updates):
            text, spans = outcome.translations[index], outcome.style_spans[index]
            if keep_person_names:
                from renpylens_sdk.entities import project_person_names
                return project_person_names(text, spans, request.entries[index], updates)
            return text, spans

        def recovery_event(kind, count):
            journal.stage('recovery', event="translation.batch_" + kind, count=count)
            if self.policy.options.quota is not None:
                with self.policy.options.quota.lock:
                    if kind == "split":
                        self.policy.options.quota.splits += 1
                    else:
                        self.policy.options.quota.recoveries += 1

        def split(indices, recovery):
            recovery_event("split", len(indices))
            middle = len(indices) // 2
            work.extend(((indices[middle:], False, recovery), (indices[:middle], False, recovery)))

        def visit(indices, retry_available, recovery):
            self.policy.check_cancelled()
            if request.histories is not None:
                runs = []
                for index in indices:
                    continuous = bool(runs and index == runs[-1][-1] + 1)
                    if continuous:
                        previous = runs[-1][-1]
                        prior, wanted = request.histories[previous], request.histories[index]
                        expected = (*prior, TranslationHistoryEntry(request.entries[previous].source,
                                    character=request.entries[previous].character))
                        key = lambda row:(row.source, row.character.get('speaker',''), row.character.get('character_id',''))
                        continuous = (list(map(key, prior)) == list(map(key, wanted)) or
                            bool(wanted) and list(map(key, expected[-len(wanted):])) == list(map(key, wanted)))
                    if not continuous:
                        runs.append([])
                    runs[-1].append(index)
                if len(runs) > 1:
                    work.extend((run, retry_available, recovery) for run in reversed(runs))
                    return
            lookups = []
            entries = []
            for index in indices:
                entry = request.entries[index]
                encoded, lookup = encode_styles(entry.source, entry.typography)
                if getattr(self, '_structured_typography',False):
                    encoded, lookup = entry.source, {}
                entries.append(replace(entry, source=encoded))
                lookups.append(lookup)
            if len(indices) > 1:
                groups = [[]]
                length = 0
                for index, entry in zip(indices, entries):
                    if groups[-1] and length + len(entry.source) > MAX_BATCH_SOURCE_CHARS:
                        groups.append([])
                        length = 0
                    groups[-1].append(index)
                    length += len(entry.source)
                if len(groups) > 1:
                    work.extend((group, retry_available, recovery) for group in reversed(groups))
                    return
            chunked = len(indices) == 1 and len(entries[0].source) > MAX_SINGLE_ITEM_CHARS

            def progress(event):
                # A numbered stream boundary is provisional until the batch is checked.
                if event.state == 'boundary':
                    return
                value, spans = decode_styles(event.text, lookups[event.index], pending=event.state == 'partial')
                if getattr(self, '_structured_typography',False):
                    spans = checked_spans(value,event.style_spans)
                on_progress(TranslationProgress(indices[event.index], value, event.state, spans))
            request_id = uuid.uuid4().hex
            try:
                subrequest = replace(request, entries=tuple(entries),
                                     source_lang=sl, target_lang=tl,
                                     history=request.histories[indices[0]] if request.histories is not None else request.history,
                                     histories=tuple(request.histories[index] for index in indices) if request.histories is not None else None)
                large_background = self.policy.options.priority == 'background' and len(indices) >= 4
                with recovery_reasoning(recovery, batch_size_escalation=large_background), journal.batch_scope(subrequest), journal.scope(request_id=request_id,
                        parent_request_id=journal.context_fields().get('request_id','')):
                    if chunked:
                        parsed = self._request_chunks(subrequest, projection_only)
                    else:
                        parsed = self._request_items(subrequest, on_progress=progress if on_progress else None)
            except CancelledError:
                raise
            except Exception as error:
                kind = translation_error_kind(error)
                if kind in (PAUSED, 'daily_quota'):
                    outcome.error = error
                    return
                if kind == "too_large" and len(indices) > 1:
                    split(indices, recovery)
                    return
                for index in indices:
                    outcome.failures[index] = kind
                    outcome.pending.discard(index)
                if outcome.error is None or kind not in ("transient", "too_large"):
                    outcome.error = error
                return

            missing = []
            candidates = []
            speaker_translations = getattr(parsed, 'speaker_translations', {})
            for position, index in enumerate(indices, 1):
                value, spans = decode_styles(parsed.get(position, ""), lookups[position - 1])
                if position - 1 in getattr(parsed,'style_spans',{}):
                    spans = checked_spans(value,parsed.style_spans[position - 1])
                if chunked and lookups[position - 1] and len(spans) != len(lookups[position - 1]):
                    value, spans = '', []
                quality = validate_translation(texts[index], value)
                candidates.append((quality, value, spans))
            collapsed = collapsed_batch_indices(
                [texts[i] for i in indices], [q.text if q.valid else '' for q, _, _ in candidates])
            for position, index in enumerate(indices, 1):
                quality, value, spans = candidates[position - 1]
                if quality.valid and position - 1 not in collapsed:
                    outcome.translations[index] = quality.text
                    speaker = speaker_translations.get(position)
                    if speaker and characters[index].get('speaker') and characters[index].get('entry_type', 'dialogue') == 'dialogue':
                        outcome.speaker_translations[index] = speaker
                    # Validation trims surrounding whitespace, so ranges follow
                    # that same trim rather than an untrimmed provider string.
                    shift = len(value) - len(value.lstrip())
                    spans = [{**span, 'start':span['start'] - shift, 'end':span['end'] - shift} for span in spans]
                    outcome.style_spans[index] = checked_spans(quality.text, spans)
                    outcome.pending.discard(index)
                    if on_progress and not chunked:
                        on_progress(TranslationProgress(index, quality.text, "boundary", outcome.style_spans[index]))
                else:
                    missing.append(index)
                    if on_progress:
                        on_progress(TranslationProgress(index, "", "reset"))
                    journal.emit("translation", "translation.quality_rejected", level="WARNING",
                                 request_id=request_id,entry_id=request.entries[index].id,index=index,
                                 reason='batch_duplicate_collapse' if position - 1 in collapsed else quality.reason,
                                 source_length=quality.source_length,
                                 output_length=quality.translation_length)
            accepted = {position for position, index in enumerate(indices) if index not in missing}
            journal.stage('validated', event='translation.validated', count=len(indices),
                          accepted=len(accepted), rejected=len(missing),request_id=request_id,
                          entry_ids=[request.entries[index].id for index in indices if request.entries[index].id])
            validation = replace(subrequest, extract_names=True) if projection_only else subrequest
            updates = checked_name_updates(getattr(parsed, 'name_updates', ()), validation, accepted)
            for update in updates:
                target = indices[update.index]
                if update.history_index is not None and request.histories is not None:
                    reference = subrequest.history[update.history_index]
                    owner_history = request.histories[target]
                    shift = 0 if list(owner_history) == list(subrequest.history) else max(
                        0, len(subrequest.history) + update.index - len(owner_history))
                    history_index = update.history_index - shift
                    if not 0 <= history_index < len(owner_history) or owner_history[history_index] != reference:
                        continue
                    update = replace(update, history_index=history_index)
                outcome.name_updates.append(replace(update, index=target))
            if request.entity_protocol == 'source-v1' and not keep_person_names:
                from renpylens_sdk.entities import localize_entity_names
                for position in accepted:
                    index = indices[position]
                    entry = request.entries[index]
                    if entry.character.get('entry_type') == 'interface':
                        continue
                    text, spans, speaker = localize_entity_names(
                        outcome.translations[index], outcome.style_spans[index], entry.source, entry.character,
                        updates, speaker_translation=outcome.speaker_translations.get(index, ''))
                    if text != outcome.translations[index] and validate_translation(entry.source, text).valid:
                        outcome.translations[index], outcome.style_spans[index] = text, spans
                    if speaker and entry.character.get('speaker') and entry.character.get('entry_type', 'dialogue') == 'dialogue':
                        outcome.speaker_translations[index] = speaker
            if chunked and accepted and on_progress and not keep_person_names:
                index = indices[0]
                on_progress(TranslationProgress(index, outcome.translations[index], 'boundary',
                                                outcome.style_spans[index], outcome.speaker_translations.get(index, '')))
            if on_progress and accepted and (missing or work):
                # Publish only checked rows before starting another subrequest. A
                # numbered boundary from the streaming parser is still provisional.
                completed = set(range(len(texts))) - outcome.pending - outcome.failures.keys()
                updates = normalized_updates(completed) if keep_person_names else ()
                for position in sorted(accepted):
                    index = indices[position]
                    text, spans = project(index, updates)
                    delivered.add(index)
                    on_progress(TranslationProgress(index, text, 'validated', spans,
                                                   outcome.speaker_translations.get(index, '')))
            if not missing:
                return
            if len(indices) == 1:
                if retry_available and not chunked:
                    recovery_event("recovery", len(missing))
                    work.append((missing, False, True))
                else:
                    outcome.failures[indices[0]] = "quality"
                    outcome.pending.discard(indices[0])
            elif len(missing) < len(indices):
                recovery_event("recovery", len(missing))
                work.append((missing, False, True))
            else:
                split(indices, True)

        work.append((list(range(len(texts))), True, False))
        while work:
            visit(*work.pop())
            if outcome.error is not None and translation_error_kind(outcome.error) not in ("transient", "too_large"):
                break
        accepted = {index for index, value in enumerate(outcome.translations)
                    if value and index not in outcome.failures and index not in outcome.pending}
        outcome.name_updates = normalized_updates(accepted)
        if keep_person_names:
            for index in accepted:
                text,spans=project(index, outcome.name_updates)
                outcome.translations[index]=text;outcome.style_spans[index]=spans
                if on_progress:on_progress(TranslationProgress(index,text,'boundary',spans))
        if projection_only:
            outcome.name_updates = []
        if on_progress and self.policy.options.purpose == 'interface':
            for index in sorted(accepted - delivered):
                on_progress(TranslationProgress(index, outcome.translations[index], 'validated',
                    outcome.style_spans.get(index, []), outcome.speaker_translations.get(index, '')))
        return outcome


    def _translate_screen_batch(self, request: BatchRequest, *, on_progress=None):
        """Number visible fields, then reassemble the original screen layout."""
        texts = [entry.source for entry in request.entries]
        characters = [entry.character for entry in request.entries]
        parts, part_characters, layouts, owners = [], [], [], []
        part_typographies = []
        for owner, (text, character) in enumerate(zip(texts, characters)):
            layout = []
            source_cursor = 0
            if character.get("screen_text"):
                # Keep separators and indentation outside the model's output.
                for index, line in enumerate(re.split(r"(\r\n|\r|\n)", text)):
                    if index % 2 or not line.strip():
                        layout.append(line)
                        continue
                    indent = line[:len(line) - len(line.lstrip())]
                    layout.append(indent)
                    # Models can drop an inline name/label even when the rest
                    # of its line is numbered. Give colon-delimited fields their
                    # own numbers too, without guessing which labels are names.
                    for field in re.split(r"([:：])", line.strip(), maxsplit=1):
                        if field in (":", "：") or not field.strip():
                            layout.append(field)
                        else:
                            layout.extend((field[:len(field) - len(field.lstrip())], len(parts),
                                           field[len(field.rstrip()):]))
                            parts.append(field.strip())
                            start = text.index(field.strip(),source_cursor)
                            source_cursor = start + len(field.strip())
                            part_typographies.append(slice_typography(request.entries[owner].typography,start,source_cursor))
                            owners.append(owner)
                            part_characters.append({**character, "screen_text": False})
            else:
                layout.append(len(parts))
                parts.append(text)
                part_typographies.append(request.entries[owner].typography)
                owners.append(owner)
                part_characters.append(character)
            layouts.append(layout)

        previews = {}
        def progress(event):
            previews[event.index] = event
            for screen_index, layout in enumerate(layouts):
                indices = [part for part in layout if isinstance(part, int)]
                if event.index not in indices:
                    continue
                value = "".join(
                    (" ".join(previews[part].text.splitlines()) if part in previews else "")
                    if isinstance(part, int) else part for part in layout)
                state = ("reset" if event.state == "reset" else "boundary" if all(
                    part in previews and previews[part].state == "boundary" for part in indices) else "partial")
                spans, offset = [], 0
                for part in layout:
                    if isinstance(part,int):
                        event_part = previews.get(part)
                        part_text, part_spans = single_line(event_part.text,event_part.style_spans) if event_part else ('',[])
                        spans.extend({**span,'start':offset+span['start'],'end':offset+span['end']} for span in part_spans)
                        offset += len(part_text)
                    else:
                        offset += len(part)
                on_progress(TranslationProgress(screen_index, value, state, checked_spans(value,spans)))

        outcome = self.translate_batch(
            BatchRequest.from_texts(parts, source_lang=request.source_lang, target_lang=request.target_lang,
                                   game_title=request.game_title, characters=part_characters, history=request.history,
                                   extract_names=request.extract_names,
                                   collect_name_translations=request.collect_name_translations,
                                   entity_protocol=request.entity_protocol,
                                   ids=[f'{request.entries[owner].id}/field/{index}' if request.entries[owner].id else ''
                                        for index, owner in enumerate(owners)],
                                   typographies=part_typographies,
                                   token_values=[request.entries[owner].token_values for owner in owners],
                                   histories=[request.histories[owner] for owner in owners] if request.histories is not None else None),
            on_progress=progress if on_progress else None,
        )
        translated = outcome.translations
        results = []
        failures, pending = {}, set()
        for screen_index, (layout, character) in enumerate(zip(layouts, characters)):
            # A missing reply invalidates the entire screen, rather than caching
            # a partial conversation that cannot be filled on the next request.
            if any(not translated[part].strip() for part in layout if isinstance(part, int)):
                results.append("")
                failed_parts = [part for part in layout if isinstance(part, int) and part in outcome.failures]
                if failed_parts:
                    failures[screen_index] = outcome.failures[failed_parts[0]]
                else:
                    pending.add(screen_index)
                continue
            results.append("".join(
                (" ".join(translated[part].splitlines()).strip() if character.get("screen_text")
                 else translated[part]) if isinstance(part, int) else part
                for part in layout
            ))
        owners = {part: index for index, layout in enumerate(layouts) for part in layout if isinstance(part, int)}
        updates = [replace(update, index=owners[update.index]) for update in outcome.name_updates]
        styles = {}
        for screen_index, layout in enumerate(layouts):
            spans, offset = [], 0
            for part in layout:
                if isinstance(part,int):
                    value, part_spans = (single_line(translated[part],outcome.style_spans.get(part,[]))
                        if characters[screen_index].get('screen_text') else
                        (translated[part],outcome.style_spans.get(part,[])))
                    spans.extend({**span,'start':offset+span['start'],'end':offset+span['end']} for span in part_spans)
                    offset += len(value)
                else:
                    offset += len(part)
            styles[screen_index] = checked_spans(results[screen_index],spans)
        return BatchResult(results, failures, pending, outcome.error,
            checked_batch_name_updates(updates, request, {index for index, value in enumerate(results) if value}),styles)

