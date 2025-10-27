from __future__ import annotations

from typing import List

from ..actions import ActionContext, ActionResult, BrowserAction, action_success


async def _open_web_browser(ctx: ActionContext) -> ActionResult:
    await ctx.page.bring_to_front()
    await ctx.after()
    return action_success()


async def _go_back(ctx: ActionContext) -> ActionResult:
    await ctx.page.go_back()
    await ctx.after(delay=ctx.policy.navigation_settle_delay)
    return action_success()


async def _go_forward(ctx: ActionContext) -> ActionResult:
    await ctx.page.go_forward()
    await ctx.after(delay=ctx.policy.navigation_settle_delay)
    return action_success()


async def _search(ctx: ActionContext) -> ActionResult:
    url = "https://www.google.com/"
    await ctx.page.goto(url)
    await ctx.after(delay=ctx.policy.navigation_settle_delay)
    return action_success({"url": url})


async def _navigate(ctx: ActionContext) -> ActionResult:
    url = ctx.require("url", "navigate requires a url argument")
    await ctx.page.goto(url)
    await ctx.after(delay=ctx.policy.navigation_settle_delay)
    return action_success({"url": url})


def navigation_actions() -> List[BrowserAction]:
    return [
        BrowserAction("open_web_browser", _open_web_browser),
        BrowserAction("go_back", _go_back),
        BrowserAction("go_forward", _go_forward),
        BrowserAction("search", _search),
        BrowserAction("navigate", _navigate),
    ]
