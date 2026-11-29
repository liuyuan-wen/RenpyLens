"""System locale detection without loading Qt."""
import locale
import sys


def system_locale_name():
    if sys.platform == "win32":
        import ctypes
        buffer = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, len(buffer)):
            return buffer.value.replace("-", "_")
    return (locale.getlocale()[0] or "en_US").replace("-", "_")
