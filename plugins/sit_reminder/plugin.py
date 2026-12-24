# -*- coding: utf-8 -*-
"""久坐提醒：累计陪你坐满一段时间就让猫过来劝一句。

时长存在插件自己的 settings.json 里（`interval_min`，默认 45 分钟），
菜单里可以直接加减——这就是 api.settings / save_settings() 的用法示例。
"""
DEFAULT_MIN = 45

_left = float(DEFAULT_MIN * 60 * 1000)


def _interval_ms(api) -> float:
    try:
        minutes = float(api.settings.get("interval_min", DEFAULT_MIN))
    except Exception:
        minutes = DEFAULT_MIN
    return max(1.0, minutes) * 60 * 1000.0


def _text(api, minutes: int) -> str:
    if api.lang == "en":
        return f"{minutes} minutes sitting, stand up and stretch"
    return f"坐了 {minutes} 分钟了，起来动动"


def on_load(api):
    global _left
    _left = _interval_ms(api)
    api.log(f"久坐提醒已加载，间隔 {_left / 60000:.0f} 分钟")


def on_tick(api, dt_ms):
    global _left
    # 猫自己在睡觉就说明你也没在折腾电脑，计时暂停
    if api.state == "sleep":
        return
    _left -= dt_ms
    if _left > 0:
        return
    total = _interval_ms(api)
    _left = total
    api.say(_text(api, int(round(total / 60000.0))))
    api.do_action("stretch")


def on_event(api, name, payload):
    # 中途喂它一条鱼，说明你刚起来过，重新计时
    global _left
    if name in ("feed", "eat"):
        _left = _interval_ms(api)


def menu_items(api):
    def bump(delta):
        def _do():
            global _left
            cur = int(round(_interval_ms(api) / 60000.0))
            new = max(5, min(240, cur + delta))
            api.settings["interval_min"] = new
            api.save_settings()
            _left = _interval_ms(api)
            api.say(f"改成 {new} 分钟" if api.lang != "en" else f"now {new} min")
        return _do

    def reset():
        global _left
        _left = _interval_ms(api)
        api.say("重新计时" if api.lang != "en" else "timer reset")

    en = api.lang == "en"
    return [
        ("Sitting: +15 min" if en else "久坐：+15 分钟", bump(15)),
        ("Sitting: -15 min" if en else "久坐：−15 分钟", bump(-15)),
        ("Reset sitting timer" if en else "重置久坐计时", reset),
    ]
