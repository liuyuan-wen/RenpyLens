"""Stable desktop error envelope, preserving public service failure codes."""
from pydantic import ValidationError
from renpylens_sdk.contracts import ServiceError


def describe_error(error):
    if isinstance(error,ServiceError): return error.to_dict()
    from updater import UpdateError
    if isinstance(error,UpdateError):
        return {'code':'UPDATE_FAILED','message':error.reason,'details':{'reason':error.reason}}
    message = str(error)
    if isinstance(error, ValidationError):
        return {"code":"INVALID_ARGUMENT", "message":"Invalid request parameters",
                "details":error.errors(include_url=False, include_context=False)}
    code = "CORE_ERROR"
    if message.startswith("EDIT_CONFLICT:"):
        code, message = "EDIT_CONFLICT", message.split(":",1)[1].strip()
    elif isinstance(error, ValueError):
        code = "INVALID_ARGUMENT"
    elif isinstance(error, TimeoutError):
        code = "TIMEOUT"
    elif isinstance(error, OSError):
        code = "IO_ERROR"
    return {"code":code, "message":message, "details":None}
