from __future__ import annotations

from typing import List

from ..actions import ActionContext, ActionResult, BrowserAction, action_success


async def _click_at(ctx: ActionContext) -> ActionResult:
    x, y = ctx.point()
    await ctx.pointer.click(x, y)
    await ctx.after()
    return action_success({"x": x, "y": y})


async def _hover_at(ctx: ActionContext) -> ActionResult:
    x, y = ctx.point()
    await ctx.pointer.move(x, y)
    await ctx.after()
    return action_success({"x": x, "y": y})


async def _scroll_document(ctx: ActionContext) -> ActionResult:
    direction = ctx.args.get("direction", "down")
    amount = 800 if direction in ("down", "right") else -800
    if direction in ("left", "right"):
        await ctx.pointer.scroll(amount, 0)
    else:
        await ctx.pointer.scroll(0, amount)
    return action_success({"direction": direction})


async def _scroll_at(ctx: ActionContext) -> ActionResult:
    x, y = ctx.point()
    direction = ctx.args.get("direction", "down")
    magnitude = int(ctx.args.get("magnitude", 800))
    magnitude = max(0, min(magnitude, 1000))

    await ctx.pointer.move(x, y)
    delta = magnitude if direction in ("down", "right") else -magnitude
    if direction in ("left", "right"):
        await ctx.pointer.scroll(delta, 0)
    else:
        await ctx.pointer.scroll(0, delta)
    return action_success({"direction": direction, "magnitude": magnitude})


async def _drag_and_drop(ctx: ActionContext) -> ActionResult:
    start_x, start_y = ctx.point()
    dest_x, dest_y = ctx.point(prefix="destination_")

    await ctx.pointer.drag((start_x, start_y), (dest_x, dest_y))
    await ctx.after()
    return action_success(
        {
            "start": {"x": start_x, "y": start_y},
            "destination": {"x": dest_x, "y": dest_y},
        }
    )


def pointer_actions() -> List[BrowserAction]:
    return [
        BrowserAction("click_at", _click_at),
        BrowserAction("hover_at", _hover_at),
        BrowserAction("scroll_document", _scroll_document),
        BrowserAction("scroll_at", _scroll_at),
        BrowserAction("drag_and_drop", _drag_and_drop),
    ]
