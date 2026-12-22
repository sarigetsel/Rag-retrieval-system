"""Create a shared object once, even when several requests arrive together."""
import threading
from collections.abc import Callable
from functools import wraps


def once[T](factory: Callable[[], T]) -> Callable[[], T]:
    lock = threading.Lock()
    created: list[T] = []

    @wraps(factory)
    def get() -> T:
        with lock:
            if not created:
                created.append(factory())
            return created[0]

    return get
