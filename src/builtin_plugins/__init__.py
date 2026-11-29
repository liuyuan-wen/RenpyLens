"""Import namespace for the shipped source packages and their shared helpers."""
from plugin_runtime.source_packages import catalog, official_root

__path__.extend(str(official_root() / item['id']) for item in catalog() if item.get('modules'))
