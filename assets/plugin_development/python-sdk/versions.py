"""Version range grammar shared by the SDK and plugin loader."""
import re

def version_matches(version, constraint):
    def parts(value):
        # Compatibility ranges compare numeric versions, including preview hosts.
        match = re.fullmatch(r'v?(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?', value.strip())
        if not match:
            raise ValueError('Versions use major.minor.patch')
        return tuple(int(part or 0) for part in match.groups())
    current = parts(version)
    for expression in constraint.split(','):
        match = re.fullmatch(r'\s*(>=|<=|==|!=|>|<)\s*(v?\d+(?:\.\d+){0,2})\s*', expression)
        if not match:
            raise ValueError('Version ranges use comma-separated comparisons')
        operator, required = match.groups()
        target = parts(required)
        if not {'>=':current>=target, '<=':current<=target, '==':current==target,
                '!=':current!=target, '>':current>target, '<':current<target}[operator]:
            return False
    return True


