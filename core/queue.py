"""Cola FIFO de un solo worker para serializar acceso a workbook/plantilla."""

import queue
import threading
from concurrent.futures import Future
from typing import Any, Callable


class SyncTaskQueue:
    def __init__(self):
        self._q: queue.Queue[tuple[Callable, tuple, dict, Future] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._worker, name="cesta-sync-queue", daemon=True)
        self._thread.start()

    def _worker(self) -> None:
        while not self._stop.is_set():
            item = self._q.get()
            if item is None:
                self._q.task_done()
                break
            fn, args, kwargs, fut = item
            try:
                if not fut.cancelled():
                    fut.set_result(fn(*args, **kwargs))
            except Exception as exc:  # noqa: BLE001
                if not fut.done():
                    fut.set_exception(exc)
            finally:
                self._q.task_done()

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future:
        fut: Future = Future()
        self._q.put((fn, args, kwargs, fut))
        return fut

    def shutdown(self, wait: bool = True) -> None:
        self._stop.set()
        self._q.put(None)
        if wait and self._thread:
            self._thread.join(timeout=5)
