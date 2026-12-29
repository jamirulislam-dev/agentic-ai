"""In-process concurrency guards for global admission and same-thread safety."""

from __future__ import annotations

from collections.abc import Callable


class ServerBusyError(Exception):
    """Raised when the server has reached its maximum concurrent request limit."""

    def __init__(self, limit: int) -> None:
        super().__init__(f"Server is at maximum concurrent request capacity ({limit}).")
        self.limit = limit


class ThreadConflictError(Exception):
    """Raised when a request targets a thread_id that already has an active run."""

    def __init__(self, thread_id: str) -> None:
        super().__init__(f"Thread '{thread_id}' already has an active request in progress.")
        self.thread_id = thread_id


class ConcurrencyCoordinator:
    """Tracks in-flight requests and active thread IDs within a single server worker.

    NOTE: This guard is process-local and intended for single-worker deployments
    using `InMemorySaver`. Distributed locking is required for multi-worker scaling.
    """

    def __init__(self, max_concurrent_requests: int = 20) -> None:
        if max_concurrent_requests < 1:
            raise ValueError("max_concurrent_requests must be at least 1.")
        self._max_concurrent_requests = max_concurrent_requests
        self._in_flight = 0
        self._active_threads: set[str] = set()

    @property
    def in_flight(self) -> int:
        """Return the current number of active API turns."""
        return self._in_flight

    @property
    def active_threads(self) -> frozenset[str]:
        """Return a snapshot of currently locked thread IDs."""
        return frozenset(self._active_threads)

    def acquire(self, thread_id: str) -> Callable[[], None]:
        """Atomically acquire a global request slot and a per-thread lock.

        Because asyncio is single-threaded and this method performs no `await`,
        the check-and-mark sequence is atomic within the event loop.

        Returns an idempotent release callback that MUST be called in a `finally` block.
        """
        if self._in_flight >= self._max_concurrent_requests:
            raise ServerBusyError(self._max_concurrent_requests)
        if thread_id in self._active_threads:
            raise ThreadConflictError(thread_id)

        self._in_flight += 1
        self._active_threads.add(thread_id)
        released = False

        def release() -> None:
            nonlocal released
            if released:
                return
            released = True
            self._in_flight = max(0, self._in_flight - 1)
            self._active_threads.discard(thread_id)

        return release
