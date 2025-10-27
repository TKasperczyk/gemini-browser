from __future__ import annotations

from typing import List

from ..actions import ActionContext, ActionResult, BrowserAction, action_success


async def _type_text_at(ctx: ActionContext) -> ActionResult:
    x, y = ctx.point()
    text = ctx.args.get("text", "")
    press_enter = bool(ctx.args.get("press_enter", True))
    clear_before = bool(ctx.args.get("clear_before_typing", True))

    await ctx.pointer.click(x, y)
    if clear_before:
        await ctx.keyboard.clear_field()
    if text:
        await ctx.keyboard.type_text(text)
    if press_enter:
        await ctx.keyboard.press("Enter")
    await ctx.after()
    return action_success({"typed_text": text})


async def _key_combination(ctx: ActionContext) -> ActionResult:
    keys = ctx.require("keys", "key_combination requires 'keys' argument")
    await ctx.keyboard.press(keys)
    await ctx.after()
    return action_success({"keys": keys})


def keyboard_actions() -> List[BrowserAction]:
    return [
        BrowserAction("type_text_at", _type_text_at),
        BrowserAction("key_combination", _key_combination),
    ]
