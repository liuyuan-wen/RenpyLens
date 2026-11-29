"""Explicit native composition for scanner and benchmark tools, never App fallback."""
from core.native_service import NativeServiceSession
from renpylens_sdk.automatic_names import NamesPolicy
from plugin_runtime.feature_packages import FEATURE_OWNERS
from plugin_runtime.source_packages import native_package_directory


class StandaloneNames(NativeServiceSession):
    def __init__(self, plugin_dir=None):
        super().__init__(plugin_dir or native_package_directory(FEATURE_OWNERS['translation.names']),
            'translation.names','names.standalone',unavailable_code='NAMES_UNAVAILABLE')
        self.policy = NamesPolicy(self.service)
