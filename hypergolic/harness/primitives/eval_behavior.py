from __future__ import annotations

from collections.abc import Awaitable, Callable
from enum import StrEnum

from hypergolic.harness.primitives.approval import ApprovalContext


class EvalBehavior(StrEnum):
    EXECUTE = "execute"
    CONDUCT = "conduct"


EvalBehaviorFn = Callable[[ApprovalContext], Awaitable[EvalBehavior]]


async def always_conduct(_ctx: ApprovalContext) -> EvalBehavior:
    return EvalBehavior.CONDUCT


async def always_execute(_ctx: ApprovalContext) -> EvalBehavior:
    return EvalBehavior.EXECUTE
