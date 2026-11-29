"""Plugin lifecycle and service routing; no application or GUI dependencies."""
from .runtime import PluginRuntime, PluginDefinition, ActivationContext
from .scope import ResourceScope

__all__ = ["PluginRuntime", "PluginDefinition", "ActivationContext", "ResourceScope"]
