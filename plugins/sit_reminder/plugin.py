# -*- coding: utf-8 -*-
"""久坐提醒：累计陪你坐满 45 分钟就让猫过来劝一句，然后重新计时。"""
INTERVAL_MS = 45 * 60 * 1000.0

_left = INTERVAL_MS


def _text(api) -> str:
    if api.lang == "en":
        return "45 minutes, stand up and stretch"
    return "坐了 45 分钟了，起来动动"


def on_load(api):
    global _left
    _left = INTERVAL_MS
    api.log("久坐提醒已加载")


def on_tick(api, dt_ms):
    global _left
    # 猫自己在睡觉就说明你也没在折腾电脑，计时暂停
    if api.state == "sleep":
        return
    _left -= dt_ms
    if _left > 0:
        return
    _left = INTERVAL_MS
    api.say(_text(api))
    api.do_action("stretch")


def on_event(api, name, payload):
    # 中途喂它一条鱼，说明你刚起来过，重新计时
    global _left
    if name in ("feed", "eat"):
        _left = INTERVAL_MS


def menu_items(api):
    def reset():
        global _left
        _left = INTERVAL_MS
        api.say("重新计时" if api.lang != "en" else "timer reset")

    return [("重置久坐计时", reset)]
