"""Shared Ren'Py semantic services used by the host and injected runtime."""

KERNEL_API_VERSION = "2"
RUNTIME_PROTOCOL_VERSION = 3

from .graph_machine import predict
from .model import (CallArgumentIR, CallSiteIR, EffectIR, ExprIR, FormalBindingIR,
                    NodeRef, PrecisionSet, ScreenActionIR, SourceLocation, SymbolRef)

__all__ = [
    "KERNEL_API_VERSION",
    "RUNTIME_PROTOCOL_VERSION",
    "predict",
    "SourceLocation", "SymbolRef", "ExprIR", "EffectIR", "NodeRef",
    "CallArgumentIR", "FormalBindingIR", "CallSiteIR",
    "PrecisionSet", "ScreenActionIR",
]
