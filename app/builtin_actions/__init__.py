from __future__ import annotations

from typing import List

from ..actions import BrowserAction
from .keyboard import keyboard_actions
from .navigation import navigation_actions
from .pointer import pointer_actions
from .system import system_actions


def builtin_actions() -> List[BrowserAction]:
    actions: List[BrowserAction] = []
    for builder in (navigation_actions, pointer_actions, keyboard_actions, system_actions):
        actions.extend(builder())
    return actions
