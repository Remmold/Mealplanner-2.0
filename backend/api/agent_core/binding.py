"""Bind a shared-core tool to an adapter.

A core tool takes `ctx: ToolContext` first. Each adapter needs a ctx-free
callable with the same remaining parameters, real (resolved) type hints and the
core docstring, so both the in-process agent and the MCP server derive identical
tool schemas from the one definition. `get_ctx` supplies the context (a closure
in-process, the verified bearer token over MCP) and `finish` shapes the result
(a pending-action reply or the MCP proposal payload for writes).
"""

from __future__ import annotations

import inspect
import typing
from collections.abc import Awaitable, Callable
from typing import Any

from api.agent_core.context import ToolContext


def bind(
    fn: Callable[..., Awaitable[Any]],
    get_ctx: Callable[[], Awaitable[ToolContext]],
    finish: Callable[[Any], Any],
    returns: type,
) -> Callable[..., Awaitable[Any]]:
    hints = typing.get_type_hints(fn)
    sig = inspect.signature(fn)
    params = [
        p.replace(annotation=hints.get(name, p.annotation))
        for name, p in list(sig.parameters.items())[1:]
    ]
    public = sig.replace(parameters=params, return_annotation=returns)

    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        bound = public.bind(*args, **kwargs)
        return finish(await fn(await get_ctx(), *bound.args, **bound.kwargs))

    wrapper.__name__ = wrapper.__qualname__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    wrapper.__signature__ = public  # type: ignore[attr-defined]
    wrapper.__annotations__ = {p.name: p.annotation for p in params} | {"return": returns}
    return wrapper
