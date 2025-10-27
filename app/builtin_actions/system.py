from __future__ import annotations

import asyncio
from typing import List

from ..actions import ActionContext, ActionResult, BrowserAction, action_from_payload, action_success


async def _wait_for_policy_delay(ctx: ActionContext) -> ActionResult:
    await asyncio.sleep(ctx.policy.wait_action_duration)
    return action_success({"waited_seconds": ctx.policy.wait_action_duration})


async def _close_tab(ctx: ActionContext) -> ActionResult:
    payload = await ctx.browser.close_current_tab()
    return action_from_payload(payload)


def system_actions() -> List[BrowserAction]:
    return [
        BrowserAction("wait_for_policy_delay", _wait_for_policy_delay, requires_page=False),
        BrowserAction("close_tab", _close_tab, requires_page=False),
    ]
