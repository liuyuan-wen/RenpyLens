"""Shared import path for the default engine adapter types and helpers."""
import sys
from builtin_plugins import adapter_implementation

sys.modules[__name__] = adapter_implementation
