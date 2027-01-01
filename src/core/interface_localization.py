"""Localize engine-identified standard interface values without model requests."""
from functools import lru_cache
import json
import re
from babel import Locale
from babel.dates import get_day_names, get_era_names, get_month_names
from renpylens_sdk.names import is_lexical_name, name_key
from renpylens_sdk.standard_ui import official_target_language, startup_labels
from renpylens_semantics.file_time import render_file_time
from renpylens_semantics.render_pack import ui_name_key, ui_source


DATE_LOCALES = dict(zip(
    ('简体中文','繁體中文','English','日本語','한국어','Français','Deutsch','Español','Português','Русский','Italiano',
     'ไทย','Tiếng Việt','Bahasa Indonesia','العربية','Türkçe','Polski','Українська','Čeština','Magyar','Nederlands','Svenska'),
    ('zh_CN','zh_TW','en_US','ja_JP','ko_KR','fr_FR','de_DE','es_ES','pt_PT','ru_RU','it_IT',
     'th_TH','vi_VN','id_ID','ar','tr_TR','pl_PL','uk_UA','cs_CZ','hu_HU','nl_NL','sv_SE')))
_DISCLAIMER = {'简体中文':'免责声明','繁體中文':'免責聲明','日本語':'免責事項','한국어':'면책 고지'}


_SPEAKER_IDENTITY_TAG = re.compile(r'\s+\(([A-Za-z0-9_.:-]+)\)\Z')


def translated_speaker(value, source, character_id=''):
    """Ignore source labels and prompt identity annotations echoed by a model."""
    value = str(value or '').strip()
    source_clean = str(source or '').strip()
    if source_clean and not is_lexical_name(source_clean):
        return ''
    source_key = source_clean.casefold()
    identity = str(character_id or '').strip()
    if identity:
        for suffix in (f' ({identity})', f'（{identity}）'):
            if (value.casefold().endswith(suffix.casefold())
                    and not source_key.endswith(suffix.casefold())):
                value = value[:-len(suffix)].strip()
                break
    echo = value.casefold()
    annotated = f'{source_key} ({identity.casefold()})' if identity else source_key
    if echo in (source_key, annotated):
        return ''
    if source_key:
        match = _SPEAKER_IDENTITY_TAG.search(value)
        if match and value[:match.start()].strip().casefold() == source_key:
            return ''
    return value


def exact_speaker(profile, source):
    """Only an explicitly translated spelling can supersede a line label."""
    if not source or not profile:
        return ''
    if not is_lexical_name(source):
        protected = profile.get('protected_spellings')
        if protected is not None:
            if name_key(source) not in protected:
                return ''
        elif not profile.get('protected_translation'):
            return ''
    if source == profile.get('display_name'):
        return str(profile.get('translated_name') or '').strip()
    matches = [alias.get('translation') for alias in profile.get('aliases') or ()
               if alias.get('source') == source]
    return str(matches[0] or '').strip() if len(matches) == 1 else ''


def speaker_label(source, character_id, manual, confirmed, machine, fallback=''):
    return (manual or confirmed or translated_speaker(machine, source, character_id) or fallback)


def localized_notice_heading(source, target_lang, profile):
    if (profile.get('entity_type') == 'term' and source.strip().casefold() == 'disclaimer'
            and profile.get('display_name','').strip().casefold() == source.strip().casefold()):
        return _DISCLAIMER.get(official_target_language(target_lang), '')
    return ''


@lru_cache(maxsize=32)
def file_time_labels(target_lang):
    locale = DATE_LOCALES.get(official_target_language(target_lang))
    if not locale:
        return {}
    labels = {'format':Locale.parse(locale).date_formats['full'].format,
              'era':get_era_names(locale=locale)[1]}
    labels.update(('weekday:%d' % key, value) for key,value in get_day_names(locale=locale).items())
    labels.update(('month:%d' % key, value) for key,value in get_month_names(locale=locale).items())
    return labels


def localized_file_time(entry, target_lang):
    return render_file_time(entry['source'], entry, file_time_labels(target_lang))


def ui_name_labels(config, profiles):
    labels = {}
    if config.get('keep_original_names', False):
        return labels
    all_by_source = {}
    name_only_sources = set()
    for profile in profiles:
        if profile.get('entity_type') != 'person' or not profile.get('character_id'):
            continue
        identity = profile['character_id']
        variables = tuple(profile.get('variable_ids') or (identity,))
        has_confirmed_var = any(variable and not str(variable).startswith('name:') for variable in variables)
        spellings = {profile['display_name']:profile.get('translated_name')}
        spellings.update((alias['source'], alias.get('translation')) for alias in profile.get('aliases', ()))
        spellings.update(profile.get('observed_name_translations', {}))
        for source, value in spellings.items():
            name = translated_speaker(value, source, identity)
            if name:
                for variable in variables:
                    labels[ui_name_key(variable, source)] = name
                cleaned = ui_source(source)
                if cleaned:
                    all_by_source.setdefault(cleaned, set()).add(name)
                    if not has_confirmed_var:
                        name_only_sources.add(cleaned)
    for source in name_only_sources:
        names = all_by_source.get(source, ())
        if len(names) == 1:
            labels[ui_name_key('', source)] = next(iter(names))
    return labels


def story_name_labels(config, profiles):
    labels = ui_name_labels(config, profiles)
    if config.get('keep_original_names'):
        return labels
    exact = {}
    for profile in profiles:
        identity = profile.get('character_id')
        if profile.get('entity_type') != 'person' or not identity:
            continue
        variables = profile.get('variable_ids') or ()
        spellings = [profile['display_name'], *(a['source'] for a in profile.get('aliases', ()))]
        # UI interpolation uses normalized keys. Dialogue must distinguish
        # case, punctuation and qualifiers even after a cached story restart.
        for source in spellings:
            name = exact_speaker(profile, source)
            if name:
                for variable in set(variables) | {identity, ''}:
                    key = json.dumps(['speaker', variable, source], ensure_ascii=True)
                    exact.setdefault(key, set()).add(name)
    labels.update({key: next(iter(values)) for key, values in exact.items() if len(values) == 1})
    return labels


def presentation_labels(config, profiles):
    language = config['target_lang']
    return {**startup_labels(language), 'file_time':file_time_labels(language),
            'ui_names':ui_name_labels(config, profiles)}
