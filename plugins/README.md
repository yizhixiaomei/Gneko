# Gneko 插件

一个插件就是一个文件夹，放在 `plugins/` 下面（exe 版是 exe 旁边的 `plugins/`）：

```
plugins/
└─ 我的插件/
   ├─ plugin.json   # 元数据
   └─ plugin.py     # 逻辑，四个函数都是可选的
```

右键菜单 →「插件」分组里会列出每个插件，勾上/取消即时生效，写进配置的 `PLUGINS_DISABLED`；「打开插件文件夹」「重载插件」也在那一组里。

## plugin.json

```json
{
  "name": "my_plugin",
  "title": "菜单里显示的名字",
  "version": "1.0.0",
  "author": "你",
  "description": "一句话说明"
}
```

`name` 要和文件夹名一致（不一致也能跑，但关掉/重载时按 `name` 记）。

## plugin.py 的四个钩子

```python
def on_load(api):               # 加载时一次
    pass

def on_tick(api, dt_ms):        # 跟着主循环，dt_ms 是这一帧的毫秒数
    pass

def on_event(api, name, payload):   # 事件，payload 是 dict
    pass

def menu_items(api):            # 返回 [("菜单文字", 回调), ...]
    return []
```

事件名：`feed`（放下鱼）、`eat`（吃到）、`catch`（抓到，`payload["kind"]` 是 `laser` 或 `cursor`）、`pet`（撸到呼噜）、`sleep`（去睡）、`drag_end`（拖完松手）、`tier_up`（亲密度跨档，v2.0.5，`payload = {"tier": "INTIMACY_TIER_1", "value": 21.0}`）、`away`（人走开了，v2.0.6）、`back`（人回来了）、`perch`（爬上窗口标题栏了，v2.0.7，`payload = {"hwnd": 12345}`）、`shutdown`（退出前）。

在 `on_event` 里再调 `api` 触发事件不会无限套娃：`emit` 有重入保护，第二层会被直接丢掉。

## api 能给什么

**只读**（属性，随便读）：

| 名字 | 含义 |
| --- | --- |
| `api.lang` | `"zh"` 或 `"en"`，用来决定文案语言 |
| `api.state` / `api.idle_sub_state` | 当前状态机状态 |
| `api.pos` / `api.size` / `api.scale` | 位置、窗口大小、缩放 |
| `api.bounds` | 可用屏幕区域 `(x0, y0, x1, y1)` |
| `api.hunger` / `api.intimacy` / `api.energy` | 三个数值 |
| `api.counters` | `{"catch":…, "pet":…, "feed":…}` |
| `api.chasing` / `api.laser_on` / `api.snack_on` | 布尔状态 |
| `api.cursor` | 当前鼠标坐标 |
| `api.uptime` | 程序已运行毫秒数 |
| `api.idle` | 主人已经多少秒没碰键鼠（v2.0.6，拿不到就是 0） |
| `api.config(key, default)` | 只读查一项目标配置 |

**能做的动作**（白名单，改不了渲染/窗口/存档）：

| 方法 | 作用 |
| --- | --- |
| `api.say(text)` | 说一句话（气泡） |
| `api.jump_to(x, y)` | 设一个目标点让它走过去 |
| `api.do_action("flip"/"jump"/"stretch"/"spin")` | 触发小动作 |
| `api.go_sleep()` / `api.wake_up()` | 睡 / 醒 |
| `api.feed_at(x=None, y=None)` | 在指定位置放一条鱼（默认光标处），吃饱了返回 False |
| `api.add_intimacy(3)` | 加亲密度（会受 `INTIMACY_MAX` 限制） |
| `api.log("…")` | 写进 `Gneko.log`，前面自动加 `[plugin]` |

**存自己的配置**（v2.0.5）：`api.settings` 是一个 dict，背后是插件文件夹里的 `settings.json`；改完调 `api.save_settings()` 落盘（返回 `True`/`False`）。文件不存在时是空字典，第一次写才创建。

```python
def on_load(api):
    api.settings.setdefault("interval_min", 45)
    api.save_settings()
```

拿不到 `pet` 本体：插件碰不到 `_render`、窗口句柄、`save()`，这样插件写崩了也炸不到猫身上。

## 出错会怎样

每个钩子单独 try/except，异常写进 `Gneko.log` 和 `Gneko_crash.log`；同一个插件**连续 5 次**抛异常（`PLUGIN_FAIL_LIMIT`）就自动停用，猫会说一句「有个插件罢工了」，其余插件照常跑。

## 两个自带的例子

- `hourly_chime`（整点报时）：`on_tick` 里看小时变了就说话 + 伸个懒腰，菜单里还有「现在几点」。
- `sit_reminder`（久坐提醒）：默认 45 分钟提醒一次，间隔存在自己的 `settings.json` 里，菜单能 ±15 分钟；猫在睡觉时暂停计时，喂鱼会重置。

想关掉全部插件：配置里 `PLUGINS_ENABLE: false`。

## 顺便说下单实例（v2.0.5）

主程序默认只允许一只猫：再启动会弹 2.5 秒提示然后自己退出。想同时开多只：加 `--allow-multi`，或把配置里的 `SINGLE_INSTANCE` 改成 `false`。

---

# Gneko plugins (English)

One folder per plugin under `plugins/` (next to the exe in packaged builds), each with `plugin.json` and `plugin.py`. Hooks: `on_load(api)`, `on_tick(api, dt_ms)`, `on_event(api, name, payload)`, `menu_items(api)`. Events: `feed`, `eat`, `catch` (`payload["kind"]` = `laser`/`cursor`), `pet`, `sleep`, `drag_end`, `away`, `back`, `shutdown`.

`api` is read-only state plus an allowlist of actions: `say`, `jump_to`, `do_action`, `go_sleep`, `wake_up`, `feed_at`, `add_intimacy`, `log`, plus `settings` / `save_settings()` for a plugin-private `settings.json` (new in v2.0.5) and `idle` (seconds since the user last touched the keyboard or mouse, new in v2.0.6). Events also include `tier_up` (intimacy crossing 20/50/80, `{"tier": ..., "value": ...}`), `away` / `back` (the user left / came back), and `perch` (climbed onto a window title bar, `{"hwnd": ...}`, new in v2.0.7). Emitting from inside an event handler is blocked on the second level. The pet object itself is never exposed, so a broken plugin cannot touch rendering, windows or saving. Exceptions are logged, and 5 consecutive failures in one plugin disable it automatically (`PLUGIN_FAIL_LIMIT`).

Samples: `hourly_chime` (speaks on the hour) and `sit_reminder` (sitting reminder whose interval is stored in its own `settings.json` and adjustable from the menu; reset by feeding the cat).
