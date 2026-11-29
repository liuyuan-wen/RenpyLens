"""Resolve game resources from the installed, active feature providers."""
from renpylens_sdk.native_guests import guest_resource_roots


def selected_guest_sources(registry, runtime):
    manifests = {item.id: item for item in registry.discover()}
    roots = []
    for service in ('translation.prefetch', 'presentation.embedded'):
        provider = runtime.selected.get(service)
        if service == 'translation.prefetch' and not runtime.providers(None, service):
            continue
        scope = runtime.scopes.get(provider)
        manifest = manifests.get(provider)
        if manifest is None or scope is None or scope.cancelled.is_set():
            continue
        data = {'services': manifest.services, 'native_guests': [
            row for row in manifest.native_guests if row['service'] == service]}
        roots.extend(guest_resource_roots(manifest.path, data))
    return tuple(roots)
