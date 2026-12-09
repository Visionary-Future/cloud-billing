# Copyright 2025 Visionary Future
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Async API helpers.

Provider SDKs are synchronous; the async API runs the sync method in a
worker thread via :func:`asyncio.to_thread` so callers in an event loop
never block it on network I/O. Same parameters, same return value.

Note: only plain functions get twins, never generators — a generator's
body executes on iteration, which :func:`asyncio.to_thread` cannot
offload. And concurrent twins on one client share its underlying
``requests.Session`` (azure, kubecost), which is not thread-safe; run
them sequentially or use one client per task.
"""

import asyncio
from functools import wraps
from typing import Awaitable, Callable, ParamSpec, TypeVar

P = ParamSpec("P")
T = TypeVar("T")

_ASYNC_NOTE = (
    "\n\nAsync variant: runs the sync method in a worker thread via "
    ":func:`asyncio.to_thread`; same parameters and return value."
)


def async_call(func: Callable[P, T]) -> Callable[P, Awaitable[T]]:
    """Return an async twin of a sync method.

    Intended for use in a class body::

        class Client:
            def fetch(self, ...) -> ...: ...

            fetch_async = async_call(fetch)

    The returned coroutine runs ``func`` in a worker thread, so the
    event loop stays responsive while the provider SDK blocks on I/O.
    """

    @wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        return await asyncio.to_thread(func, *args, **kwargs)

    wrapper.__doc__ = (func.__doc__ or "") + _ASYNC_NOTE
    return wrapper
