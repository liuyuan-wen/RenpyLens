# -*- coding: utf-8 -*-
"""Save-slot dates, formatted from a locale table shared with the guest."""
from __future__ import unicode_literals

from datetime import datetime
import re


_TIMESTAMP = re.compile(r'([A-Za-z]+),\s+([A-Za-z]+)\s+([0-9]{1,2})\s+([0-9]{4}),\s+([0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?)\Z')
MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
          'September', 'October', 'November', 'December')
WEEKDAYS = ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday')


def render_file_time(source, metadata, labels):
    if not labels or metadata.get('role', metadata.get('purpose')) not in ('button_label', 'other_ui'):
        return None
    screen = metadata.get('context_key', '').split('/', 1)[0]
    hints = metadata.get('disambiguation', '') + ' ' + (metadata.get('template') or '')
    if screen not in ('load', 'save', 'file_slots') and not re.search(r'\bfile_time\b', hints):
        return None
    match = _TIMESTAMP.match(source.strip())
    if not match:
        return None
    weekday, month, day, year, clock = match.groups()
    try:
        value = datetime(int(year), MONTHS.index(month) + 1, int(day), *map(int, clock.split(':')))
    except ValueError:
        return None
    if weekday != WEEKDAYS[value.weekday()]:
        return None
    parts = dict(y=year, M=str(value.month), d=str(value.day), dd='%02d' % value.day,
                 EEEE=labels['weekday:%d' % value.weekday()], MMMM=labels['month:%d' % value.month],
                 G=labels['era'])
    return labels['format'] % parts + ' ' + clock
