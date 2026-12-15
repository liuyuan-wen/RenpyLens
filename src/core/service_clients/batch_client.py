"""Host scheduling and localized error adaptation around the public batch client."""
from concurrent.futures import CancelledError
from request_policy import RequestPolicy, RateLimitError, KeyExpiredError
from renpylens_sdk.batch import BatchClient as PublicBatchClient
from renpylens_sdk.contracts import ServiceError


class BatchClient(PublicBatchClient):
    def __init__(self, service, provider_id, config, options):
        self.policy = RequestPolicy(options)
        quota = options.quota
        super().__init__(service, provider_id, config, priority=options.priority, purpose=options.purpose,
            quota={'id':quota.id, 'rpm':60/quota.interval} if quota else None, cancel=options.cancel_event)

    def translate_batch(self, request, *, on_progress=None):
        self.policy.check_cancelled()
        try: result = super().translate_batch(request, on_progress=on_progress)
        except ServiceError as error:
            if error.code == 'CANCELLED': raise CancelledError(str(error)) from error
            raise
        quota = self.policy.options.quota
        if quota:
            with quota.lock:
                for key,value in self.last_quota.items(): setattr(quota,key,getattr(quota,key)+value)
        error = result.error
        if isinstance(error, ServiceError):
            if error.code in ('rate_limit','daily_quota'): result.error = RateLimitError.from_details(error.details)
            elif error.code == 'key_expired': result.error = KeyExpiredError(str(error))
        return result
