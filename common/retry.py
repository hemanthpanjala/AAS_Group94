"""Retry with exponential backoff for flaky sources."""
import time


class TransientSourceError(OSError):
    """A read that may work if tried again (timeout, busy feed)."""


# Only failures that can go away on their own. A missing file, a permission error or a
# parse error will fail the same way every time, so those fail at once.
TRANSIENT_ERRORS = (TransientSourceError, TimeoutError, ConnectionError)


def with_retry(fn, *, audit, stage, source_id, retries=3, backoff=0.2, factor=2.0, sleep=time.sleep):
    """Call fn(), retrying transient errors up to `retries` times after the first attempt."""
    delay = backoff
    for attempt in range(1, retries + 2):
        try:
            result = fn()
        except TRANSIENT_ERRORS as e:
            if attempt > retries:
                audit.log(stage, "read_failed", status="error", source_id=source_id,
                          attempt=attempt, error=type(e).__name__, reason="retries exhausted")
                raise
            audit.log(stage, "read_retry", status="warn", source_id=source_id, attempt=attempt,
                      error=type(e).__name__, next_delay_s=round(delay, 3))
            sleep(delay)
            delay *= factor
        else:
            if attempt > 1:
                audit.log(stage, "read_recovered", source_id=source_id, attempt=attempt)
            return result
