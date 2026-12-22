# -*- coding: utf-8 -*-
"""整点报时：跨过整点的那一帧说一句话，其他时候什么都不做。

插件约定（v1）：
  on_load(api)            —— 加载时调用一次，适合读配置、初始化
  on_tick(api, dt_ms)     —— 跟着主循环走，dt 是这一帧的毫秒数
  on_event(api, name, p)  —— feed / eat / catch / pet / sleep / drag_end / shutdown
  menu_items(api)         —— 返回 [("菜单文字", 回调), ...]，会出现在右键菜单「插件」组下面

api 只能读状态、只能做白名单动作（说话、走动、小动作、睡/醒、放鱼、加亲密度），
碰不到渲染、窗口和存档。插件自己抛异常不会拖垮猫：连续 5 次就会被自动停用。
"""
import time

_last_hour = None


def _text(api, hour: int) -> str:
    if api.lang == "en":
        return f"{hour} o'clock, drink some water"
    return f"{hour} 点了，喝口水吧"


def on_load(api):
    api.log("整点报时已加载")


def on_tick(api, dt_ms):
    global _last_hour
    hour = time.localtime().tm_hour
    if _last_hour is None:
        _last_hour = hour
        return
    if hour == _last_hour:
        return
    _last_hour = hour
    api.say(_text(api, hour))
    api.do_action("stretch")


def menu_items(api):
    def now():
        hour = time.localtime().tm_hour
        api.say(_text(api, hour))

    return [("现在几点", now)]
