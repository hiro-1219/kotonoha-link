from __future__ import annotations


def should_capture(
    user_text: str,
    *,
    trigger: str,
    keywords: list[str],
    hotkey_armed: bool = False,
) -> bool:
    if trigger == "every_turn":
        return True
    if trigger == "hotkey":
        return hotkey_armed
    if trigger == "on_demand":
        lowered = user_text.lower().strip()
        return any(kw.lower() in lowered for kw in keywords)
    return False
