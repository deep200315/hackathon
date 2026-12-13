"""Conversations kept in memory per (session id, size); the least recently used one is dropped beyond a maximum."""
import threading
from collections import OrderedDict
from typing import Callable, Generic, Tuple, TypeVar

T = TypeVar("T")


class SessionPool(Generic[T]):
    """An LRU of conversations, made on first use by `make(size)`."""

    def __init__(self, limit: int, make: Callable[[str], T]) -> None:
        self._limit = limit
        self._make = make
        self._items: "OrderedDict[Tuple[str, str], T]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session_id: str, size: str) -> T:
        key = (session_id, size)
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
            else:
                self._items[key] = self._make(size)
                while len(self._items) > self._limit:
                    self._items.popitem(last=False)
            return self._items[key]

    def drop(self, session_id: str) -> None:
        with self._lock:
            for key in [key for key in self._items if key[0] == session_id]:
                del self._items[key]
