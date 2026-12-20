"""Per-request Finviz API key for multi-user (hosted) deployments.

Local stdio use never touches this module's state: when no request key is
active, clients fall back to their own ``api_key`` and ``FINVIZ_API_KEY``
exactly as before.

A hosted server wraps each tool call in :func:`use_request_api_key`. While a
request key is active it always wins, and an *empty* request key means "this
caller has no key": it never falls back to the operator's environment key, so
one user can never borrow another credential by accident.
"""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator, Optional

_REQUEST_API_KEY: ContextVar[Optional[str]] = ContextVar(
    "finviz_request_api_key", default=None
)


def request_api_key_active() -> bool:
    """Return True while a hosted request has set (or cleared) the key."""
    return _REQUEST_API_KEY.get() is not None


def get_request_api_key() -> Optional[str]:
    """Return the active request key, or None if none is active or it is empty."""
    key = _REQUEST_API_KEY.get()
    return key.strip() or None if key is not None else None


@contextmanager
def use_request_api_key(api_key: Optional[str]) -> Iterator[None]:
    """Use ``api_key`` for every Finviz call made inside this block.

    Pass ``None`` or ``""`` to run the block with no key at all (no fallback
    to ``FINVIZ_API_KEY``).
    """
    token = _REQUEST_API_KEY.set((api_key or "").strip())
    try:
        yield
    finally:
        _REQUEST_API_KEY.reset(token)
