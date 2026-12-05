"""Thread-safe event bus used by the pipeline and the SSE web endpoint."""
from __future__ import annotations

import queue
import threading
import time
from typing import Any, Dict, List


class EventBus:
    """Fan-out bus with a bounded in-memory event history."""

    def __init__(self, history_size: int = 1000) -> None:
        self._lock = threading.Lock()
        self._subscribers: List[queue.Queue] = []
        self._history: List[Dict[str, Any]] = []
        self._history_size = history_size
        self._counter = 0

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=2000)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def emit(self, event_type: str, **data: Any) -> Dict[str, Any]:
        event: Dict[str, Any] = {
            "id": self._next_id(),
            "type": event_type,
            "time": time.strftime("%H:%M:%S"),
        }
        event.update(data)
        with self._lock:
            self._history.append(event)
            if len(self._history) > self._history_size:
                del self._history[: len(self._history) - self._history_size]
            subscribers = list(self._subscribers)
        for q in subscribers:
            try:
                q.put_nowait(event)
            except queue.Full:
                # Slow client: drop the oldest event to keep the stream live.
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except (queue.Empty, queue.Full):
                    pass
        return event

    @property
    def history(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._history)

    def _next_id(self) -> int:
        with self._lock:
            self._counter += 1
            return self._counter
