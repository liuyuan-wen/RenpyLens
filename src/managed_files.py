"""Stable ownership declarations for whole files installed in game directories."""


def is_managed_file(content, kind):
    if not isinstance(content, bytes):
        return False
    marker = b'RENPYLENS_MANAGED_FILE: ' + kind.encode('ascii')
    for line in content.removeprefix(b'\xef\xbb\xbf').splitlines()[:16]:
        line = line.strip()
        if line in (b'# ' + marker, b'// ' + marker):
            return True
        if line and not line.startswith((b'#', b'//')):
            break
    return False


def managed_file(content, kind, *, comment=b'#'):
    if is_managed_file(content, kind):
        return content
    bom = b'\xef\xbb\xbf' if content.startswith(b'\xef\xbb\xbf') else b''
    return bom + comment + b' RENPYLENS_MANAGED_FILE: ' + kind.encode('ascii') + b'\n' + content[len(bom):]
