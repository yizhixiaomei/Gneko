# Gneko

一只住在 Windows 桌面上的像素猫。会自己溜达、跟你玩、追你的鼠标，被拎起来还会被甩飞。

原版：Linux Oneko（1990 年的 X11 桌面猫），这里是用 tkinter + Win32 API 重写的版本。

**简体中文** | [English](README.en.md)

![preview](docs/preview.png)

![platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)
![python](https://img.shields.io/badge/python-3.9%2B-3776AB)
![deps](https://img.shields.io/badge/deps-Pillow%20only-2F6F4E)
![license](https://img.shields.io/badge/license-MIT-green)

## 特性

- **真透明**：Win32 分层窗口 + 色键（`#ff00ff`），透明区域可穿透点击，不会有白底方块
- **像素锐利**：整数倍最近邻放大 + 进程 DPI 感知，1x–6x 随时切换
- **八方向行走**：`upleft / upright / dwleft / dwright` 素材复用，斜着走也自然
- **自适应帧率**：走路约 24ms 一帧，发呆/睡觉降到 55ms
- **会追人**：距离越远跑得越快（最高 2.6 倍速），贴到光标 16px 内就"抓住"撒欢；鼠标猛甩更兴奋，真不动了才失去兴趣
- **甩飞**：拎起来快速一甩，带惯性飞出去、撞屏幕边缘反弹，落地还摔懵一下
- **多猫联机**：UDP 广播坐标，开两只就会互相追；对方关掉后 2.5s 自动忘掉它
- **不挡手**：穿透点击模式（`Ctrl+Alt+G` 一键切换）
- **只跑一只**：单实例锁（v2.0.5），手滑点两次不会叠出两只猫，`--allow-multi` 可绕过
- **知道你走了**：人离开电脑超过 3 分钟它就自己趴下睡，你一动键盘鼠标它醒过来伸懒腰（v2.0.6）
- **托盘常驻**：右下角托盘图标，左键把它叫到鼠标跟前，右键直接弹同一个菜单；还能一键设开机自启（v2.0.6）
- **爬窗口**：偶尔爬到你正在用的窗口标题栏上蹲一会儿，窗口一动它跟着挪，窗口切走或蹲够了就掉下来摔懵（v2.0.7）
- **可调教**：50+ 项行为参数写在 `Gneko_config.json`
- **9 套预制皮肤**：橘猫、银灰、粉猫、薄荷、天空、香芋、咖啡、雪白、墨黑，右键一键换皮

## 皮肤

`skins/` 下每套皮肤是一份完整素材包（换色后的动作帧 + `mouse.png`），文件名规则和 `Gneko_png` 完全一样。

| 名字 | 中文 | 名字 | 中文 |
| --- | --- | --- | --- |
| `orange` | 橘猫 | `lavender` | 香芋 |
| `gray` | 银灰 | `coffee` | 咖啡 |
| `pink` | 粉猫 | `snow` | 雪白 |
| `mint` | 薄荷 | `black` | 墨黑 |
| `sky` | 天空 | `classic` | 原版黑白（用 `Gneko_png`） |

![skins](docs/skins_preview.png)

切换方式（三种任选）：

1. **右键菜单 → 皮肤**，点哪个立刻换，自动写回配置
2. 改 `Gneko_config.json` 里的 `"SKIN": "orange"`，重启生效
3. 命令行临时试：`py -3 Gneko.py --skin snow`

`SKIN` 填 `classic`（或留空）就用 `SPRITE_FOLDER`（默认 `Gneko_png`）里的原版素材；填别的名字则去 `SKINS_DIR/skins/<名字>/` 找素材，目录不存在或没有 PNG 会自动退回原版并打一行警告。

### 自己做一套皮肤

原版像素画只有两个颜色：**纯黑身体 + 白色描边**，所以换肤本质就是换这两色。

```bash
# 1. 编辑 tools/make_skins.py 里的 SKINS 字典，加一行 (中文名, 身体色, 描边色)
# 2. 重新生成全部皮肤
py -3 tools/make_skins.py
```

不想跑脚本也行：复制 `skins/orange` 改成新名字，直接用画图/像素工具改 PNG 保存。文件名规则（`up1`、`dwleft2`、`sleep1`、`utogi`…）保持不变就会被识别；一套皮肤最少只要 `right1/right2` 两帧加一只 `awake` 就能跑，缺的动作会自动回退。

## 下载

不想自己搭环境的话，直接去 [Releases](https://github.com/yizhixiaomei/Gneko/releases) 页面拿打包好的文件：

- `Gneko-vX.Y.Z-windows-x64.exe`：**免装 Python 的单文件版**，下载双击即用（约 20 MB）
- `Gneko-vX.Y.Z-source.zip`：完整源码 + 素材 + 九套皮肤
- `Gneko-cursor-pack.zip`：Windows 像素猫光标包（`.cur` / `.ani` + 一键安装脚本）
- `SHA256SUMS.txt`：三个包的 SHA256 摘要

想确认下载到的确实是原版，下载后算一遍哈希，和 Release 说明里的表格（或 `SHA256SUMS.txt`）对比，一致再用：

```powershell
Get-FileHash ".\Gneko-vX.Y.Z-windows-x64.exe" -Algorithm SHA256
```

exe 首次启动会在**自己所在目录**生成 `Gneko_config.json`、`Gneko.log` 与 `Gneko_crash.log`（崩溃时才写内容），右键菜单、换皮肤、命令行参数全部和源码版一致。

## 环境要求

源码运行需要：

- **Windows 10 / 11**（Win32 分层窗口 + 系统光标接口），或 **Linux（X11）**
- Python 3.9+，带 tkinter
- [Pillow](https://python-pillow.org/)（唯一的第三方依赖）

用 Release 里的 exe 则什么都不用装，Windows 10/11 64 位直接跑。

## Linux

Linux 版是同一份 `Gneko.py`，靠 `sys.platform` 分支切换平台实现，**没有第二份源码要维护**。

```bash
sudo apt install python3-tk python3-pil fonts-noto-cjk   # Debian / Ubuntu
./linux/gneko                                            # 直接跑
./linux/install.sh                                       # 装进 ~/.local（启动器 + 菜单项）
./linux/install.sh --autostart                           # 再加登录自启
./linux/uninstall.sh                                     # 卸载（不动配置和源码）
```

Fedora 是 `sudo dnf install python3-tkinter python3-pillow`，Arch 是 `sudo pacman -S tk python-pillow`。

### Linux 上和 Windows 不一样的地方

| 功能 | Windows | Linux |
| --- | --- | --- |
| 透明 | 色键透明（`transparentcolor` + 分层窗口） | **X11 SHAPE 扩展**，每帧按猫的轮廓裁剪窗口，空白处真的没有像素 |
| 点击穿透 | `WS_EX_TRANSPARENT` | 清空窗口的 SHAPE 输入区域，效果一样 |
| 老鼠光标 | `SetSystemCursor` 全局替换 | 没有跨桌面环境的 API，**跳过该功能**，日志里会写一行说明 |
| 置顶 / 无边框 | `overrideredirect` + `SetWindowPos` | `overrideredirect` + `-topmost`，由窗口管理器配合 |
| Esc 退出 / `Ctrl+Alt+G` | `GetAsyncKeyState` | `XQueryKeymap` 全局读键，不用抢焦点、不用抓键 |
| 配置与日志 | 程序目录 | XDG：`~/.config/gneko/`、`~/.local/state/gneko/` |
| 屏幕范围 | 多显示器 + 任务栏工作区 | 整块屏幕（各桌面环境 `_NET_WORKAREA` 差异大，暂不读） |
| 中文字体 | 系统自带 | 自动挑 Noto Sans CJK / 文泉驿；都没有会提示装 `fonts-noto-cjk` |

已知限制：

- 只支持 **X11**（含 Wayland 上的 XWayland）。纯 Wayland 原生协议下 Tk 拿不到 SHAPE，窗口会退化成方框。
- 需要合成器不是必须的——SHAPE 是 X11 服务端裁剪，不吃 compositor。
- 系统光标不替换，所以追鼠标时鼠标仍是普通箭头（Windows 上才有小老鼠）。


## 快速开始

```bash
git clone <this-repo> gneko
cd gneko
pip install -r requirements.txt
```

双击 `Gneko.py`，或者：

```bash
pyw -3 Gneko.py          # 无控制台启动（日常推荐）
py -3 Gneko.py           # 带控制台，方便看报错
```

首次启动会自动生成 `Gneko_config.json`，日志写在 `Gneko.log`（`pythonw` 没有控制台，异常都进这里）。这两个文件已经在 `.gitignore` 里。

### 英文版源码

`Gneko_en.py` 是同一份代码的完整英文版：**注释、文档字符串、日志输出、右键菜单、气泡台词、命令行帮助全部是英文**，逻辑与 `Gneko.py` 一模一样（已用 AST 逐节点比对，只差皮肤别名列表里少了个中文别名）。

```bash
py -3 Gneko_en.py             # 英文版
py -3 Gneko_en.py --skin snow # 参数也通用
```

两个文件共用同一个 `Gneko_config.json` 和 `skins/` 目录，换着跑不会互相打架。想维护自己的 fork 时，改完中文版把注释一起翻过去就行——两份代码结构完全一致。

## 打包成 exe

需要发给没有 Python 的人时，在仓库根目录跑：

```powershell
pwsh -File tools\build_exe.ps1                        # 中文版 → dist\Gneko.exe
pwsh -File tools\build_exe.ps1 -Entry Gneko_en.py -Name Gneko-en   # 英文版
```

脚本会先把 `docs/gneko.ico` 从 `awake.png` 现场生成，再调 PyInstaller 打成 **单文件、无控制台** 的 exe（约 20 MB，首次启动要多等一两秒解压）。

打包逻辑里有两个关键点，改代码时别弄丢：

- 素材（`Gneko_png/`、`skins/`）被塞进 exe，运行时 PyInstaller 解压到临时目录，代码通过 `ASSET_ROOT`（即 `sys._MEIPASS`）去找；
- 配置和日志必须写进**用户目录**，所以冻结后 `APP_DIR` 取 `sys.executable` 所在目录——否则设置会被写进临时目录，退出即丢。

## 操作

| 操作 | 效果 |
| --- | --- |
| 左键拖动 | 把它拎到任意位置，松手后可能贴边磨爪子 |
| 左键甩动 | 松手手速 > 900 px/s 就带惯性飞出去，撞屏幕边缘会弹 |
| 左键双击 | 原地转圈 3 秒 |
| 右键 | 菜单：大小 / 速度 / 皮肤 / 跟随 / 气泡 / 穿透 / 睡觉 / 回鼠标处 / 重载素材 / 退出 |
| 点任意地方 | 提升"兴趣值"，它会更快凑过来 |
| `Ctrl+Alt+G` | 切换穿透点击 |
| `Ctrl+Alt+L` | 拿起 / 收起激光笔 |
| `Ctrl+Alt+F` | 喂它一条小鱼干 |
| 托盘左键 | 把猫叫到鼠标跟前（Windows） |
| 托盘右键 | 弹出同一个菜单（Windows） |
| `Esc` | 退出 |

> 穿透点击开着的时候点不到猫本身，先用 `Ctrl+Alt+G` 关掉再右键。

改动会写回 `Gneko_config.json`。

## 行为

状态机：`idle / walk / pet / scratch / groom / sleep / play / avoid / sit_approach / sit_cursor / spin_action / flung / flip / jump / stretch / dizzy`

发呆时会自己加戏：翻跟头（`flip`，压扁上下翻过去）、蹦跳（`jump`，窗口按抛物线起落 22px）、伸懒腰（`stretch`）、被甩飞后爬起来发晕（`dizzy`）。这些动作**不占新的美术资源**，全部由 `awake` 帧实时变形出来（缩放/翻转/小幅旋转），在 `SpriteBank.variant()` 里缓存，第一次触发时算一次就够了；窗口形状掩码同样走 `_prepare()`，所以 Linux 下 XShape 轮廓也跟着变。
右键菜单：`转个圈 / 翻个跟头 / 跳一下 / 伸懒腰`，晕眩只在被甩飞后按概率触发。

**撸猫**：鼠标停在猫身上别动，约 `PET_PURR_MS`（0.6 秒）它就开始呼噜「呼噜噜~」，并轻轻左右蹭——这 14 帧摇摆同样是从 `awake` 帧现算的小幅旋转，不占新素材；继续停到 `PET_HAPPY_MS`（3.8 秒）它会再「喵~」一声。只有快速划过（不足 `PET_POKE_MS`，0.22 秒）才会被吐槽「别戳啦」。呼噜顺带把兴趣值顶上去，撸完它更愿意跟你玩；`PET_ON_HOVER` 关掉则整段互动都不触发。

**激光笔**：右键菜单 `激光笔` 或 `Ctrl+Alt+L` 拿起激光笔。红点跟着鼠标走——你的鼠标就是笔，指哪落在哪（指针右下 `LASER_OFFSET` 像素处，免得被箭头盖住），带弹簧惯性：甩得快会略微滞后，收笔时轻轻回弹，撞到屏幕/工作区边缘会弹一下。红点是独立置顶小窗口（Windows 用色键透明 + `WS_EX_TRANSPARENT` 点击穿透，Linux 用 XShape 裁成圆形），不接收鼠标点击，不会挡住你干活。它一出现，猫就把它当猎物：忽略体力、忽略兴趣衰减、不再矜持不再尾随，追的时候还会额外加速（`LASER_CHASE_SPEED_MULT`）、取消临近目标时的减速和路径平滑，否则永远扑不到。扑到一次，红点被撞开一下、又被你的鼠标拉回去，猫接着追；扑够 `LASER_MAX_CATCH` 次、或超过 `LASER_LIFETIME_SEC` 秒，这轮就收工。跟手的速度上限是 `LASER_FOLLOW_SPEED`（默认 1600 px/s，够跟住快速甩动）。

追鼠标分四种性格，每 0.9–2.6 秒才重掷一次（不会每帧乱跳把走位抖成筛子）：

| 子模式 | 行为 |
| --- | --- |
| `chase_normal` | 直线扑向光标 |
| `chase_follow` | 保持 90–140px 尾随 |
| `chase_shy` | 太近会后退（刚抓完一轮或累了才会这样） |
| `chase_pounce` | 兴趣值高时加速猛扑 |

猫有体力：追捕时消耗，发呆/睡觉恢复，低于阈值就懒得追了。

追到位就停，不再原地打转：`chase_follow` 会一路贴到约 70px 就站住，`chase_shy` 退到 65px 那一圈也站住（以前是每帧往外弹一下又追回来，看着就像永远卡在同一个距离上）。另外，猫正趴在你光标边上（`sit_cursor`）时丢小鱼干或点亮激光笔，它会立刻起身去追，不会再钉在原地干瞪眼等到 `SIT_MAX_DURATION` 结束。

追捕时系统箭头光标会换成 oneko 原版的小老鼠（`Gneko_png/mouse.png`，17×12，热点 8,7）：
用 `CopyIcon` + `SetSystemCursor` 临时替换 `IDC_ARROW`，整个桌面生效但不影响 I 型光标；
猫停下、被拎起或程序退出都会还原。万一被强杀没还原，执行 `py -3 Gneko.py --restore-cursor`。

**喂食与饥饿度**：右键菜单 `喂它一条小鱼干` 或 `Ctrl+Alt+F`，会在鼠标下方丢一条小鱼干（32×20 的独立置顶窗口，画的不是新素材，是代码里 PIL 现画的）。猫看见就直奔过去，路上不会随便停下发呆，速度乘 `FEED_CHASE_SPEED_MULT`（1.9 倍）小跑；走到 `FEED_EAT_DIST`（16px）以内一口吃掉，说「好吃！」，蹦一下，饥饿度涨 `FEED_HUNGER_GAIN`（30，饿到 `HUNGER_LOW` 以下时多给 20%）。小鱼干 30 秒没人理就自己没了。

饥饿度是会掉的状态：每分钟掉 `HUNGER_DECAY_PER_MIN`（4 点），低于 `HUNGER_LOW`（30）会不时念叨「饿…」，低于 `HUNGER_WEAK`（5）走路速度只剩 60%（腿软）。吃到 `FEED_FULL_LINE`（95）以上再喂，它会说「吃不下了」不接。饥饿度和时间戳都存在 `Gneko_config.json` 里（`HUNGER` / `HUNGER_TS`），关掉程序期间也照常算，重开时按离开的分钟数补扣——放一整天不管，回来它已经在喊饿了。`FEED_ENABLE` 关掉就完全没有这套。

**亲密度（v2.0.3 新增）**：0–100，慢慢涨，掉得很慢。喂一条鱼 +3（`INTIMACY_PER_FEED`）、撸出呼噜 +2（`INTIMACY_PER_PURR`）、拍到红点 +1（`INTIMACY_PER_CATCH`）、追到光标跟前 +0.5（`INTIMACY_PER_FOLLOW`）。不管它每天掉 `INTIMACY_DECAY_PER_DAY`（5 点），关掉程序那段时间也照算——但一天不看它也就掉 5 点，不会一夜清零。

三档解锁全是**行为变化**，没有新素材、不弹成就框：

| 亲密度 | 行为 |
| --- | --- |
| 20 | 更黏人：鼠标停住时主动凑到光标边趴下的概率从固定 10% 涨到最高约 35% |
| 50 | 看着你：你切换前台窗口时，它会朝那个窗口走几步再坐下（每 0.9 秒探一次，只在发呆/走路时生效，不打断追捕和吃饭） |
| 80 | 叼东西：偶尔（平均一分多钟）跑到屏幕边上叼回一颗亮蓝珠子，放到你光标旁边说「给你的」，珠子 9 秒后消失，120 秒内不会再捡 |

右键菜单上半部分有一条「亲密度 42 / 100」的细进度条，下面一行小字写着已解锁哪几档、离下一档还差多少。`INTIMACY_ENABLE` 关掉后加成、衰减、菜单进度条一并停掉。

**崩溃兜底（v2.0.3 新增）**：目标只有一个——猫不能无声消失。

- 主线程、子线程的未捕获异常都进 `Gneko_crash.log`（带版本号、Python 版本、平台、时间和 traceback），日志超 256 KB 自动轮换重写。
- 动画主循环单帧出错不再直接把整只猫搞没：记盘 → 把状态拉回安全区（停止追捕、放下鱼干/珠子、回到发呆）→ 三秒后继续跑；连续出错 15 次才会停下动画循环，停之前说一句「我有点不对劲…」并写崩溃日志，**右键菜单仍然可用**，能正常退出。
- Tk 回调里的异常独立计数，出错太多只提示一次，不会刷屏把界面刷死。
- 启动横幅从 `v2` 改成明确的版本号（现在是 `v2.0.6`），和崩溃日志里的版本对得上，报 bug 时对一眼就知道是哪个包。

**知道你走了（v2.0.6 新增）**：每 0.5–1 秒问一次系统的空闲时间（`GetLastInputInfo`）。键鼠 3 分钟没动（`IDLE_SLEEP_SEC`），猫就自己趴下睡；你一动键盘或鼠标，它立刻醒、伸个懒腰说「你回来啦」。这期间它不会按自己的计时乱跑乱醒，真的像在陪你上班。插件会收到 `away` / `back` 两个事件，`api.idle` 能读到你已经多少秒没动过。Linux 没有这个系统接口，功能自动关闭。

**托盘图标 + 开机自启（v2.0.6 新增）**：右下角托盘里放一个小猫头（`docs/gneko.ico`）。

- 左键单击：把猫叫到鼠标跟前；
- 右键：弹出和猫身上一模一样的菜单（大小、皮肤、开关、插件全在）；
- 菜单里的「托盘图标」「开机自启」两个 ✓ 开关即时生效。开机自启只写当前用户的 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`，不需要管理员，关掉就把那一项删干净。

**爬窗口（v2.0.7 新增）**：它闲下来时会打量你前台那个窗口——够宽够高、标题栏在屏幕上看得到，就有 12% 的概率决定爬上去（`WINDOW_PERCH_CHANCE`）。

- 爬的过程是「先走到窗口左下角，再贴着标题栏往上爬」，速度是按正常走路的 1.4 倍（`WINDOW_PERCH_SPEED_MULT`），所以你会看到它真的一步步往上挪；
- 到了标题栏就蹲下，一蹲 4–11 秒（`WINDOW_PERCH_SIT_MIN_MS` / `MAX_MS`），期间会小幅度左右挪位置，像在找个舒服的地方；
- 窗口移动它就跟着挪，窗口切到前台（你 Alt+Tab 换走了）或者它蹲够了，就**带重力掉下来**（`WINDOW_PERCH_GRAVITY`），落地摔懵一下再爬起来；
- 爬完有 25 秒冷却（`WINDOW_PERCH_COOLDOWN_MS`），不会一直爬；右键菜单里有「爬窗口」开关，不喜欢直接关掉；
- 贴着屏幕上沿的全屏/最大化窗口不爬（标题栏在屏幕外面，爬上去看不见猫）。插件会收到 `perch` 事件。

## 插件（v2.0.4 新增）

`plugins/` 下每个文件夹就是一个插件（exe 版第一次运行会把内置示例复制到 exe 旁边的 `plugins/`，之后随便改）：

```
plugins/
└─ 我的插件/
   ├─ plugin.json   # name / title / version / author / description
   └─ plugin.py     # 逻辑
```

`plugin.py` 里四个函数都是可选的：`on_load(api)`、`on_tick(api, dt_ms)`、`on_event(api, name, payload)`、`menu_items(api)`。事件有 `feed`（放下鱼）、`eat`（吃到）、`catch`（抓到，`payload["kind"]` 是 `laser`/`cursor`）、`pet`（撸出呼噜）、`sleep`、`drag_end`、`shutdown`。

`api` 的设计是**只读状态 + 白名单动作**，插件拿不到 `GnekoPet` 本体，所以碰不到渲染、窗口和存档：

| 能做什么 | 具体 |
| --- | --- |
| 读状态 | `state`、`pos`、`size`、`scale`、`bounds`、`hunger`、`intimacy`、`energy`、`counters`、`chasing`、`laser_on`、`snack_on`、`cursor`、`uptime`、`lang`、`config(key)` |
| 改行为 | `say`（说话，受 3 秒节流）、`jump_to(x, y)`（只设目标点）、`do_action("flip"/"jump"/"stretch"/"spin")`、`go_sleep`、`wake_up`、`feed_at(x, y)`、`add_intimacy(n)` |
| 存自己的东西 | `settings`（插件目录下的 `settings.json`，读写都行，没有就是 `{}`）、`save_settings()` 写回磁盘 |
| 记账 | `log("…")`，自动带上 `[plugin]` 前缀写进 `Gneko.log` |

每个钩子单独 try/except：同一个插件**连续 5 次**抛异常（`PLUGIN_FAIL_LIMIT`）就自动停用并说一句「有个插件罢工了」，其他插件照跑；异常同时进 `Gneko.log` 和 `Gneko_crash.log`。右键菜单「插件」分组里能单独开关每个插件（即时生效，写进 `PLUGINS_DISABLED`），还有「打开插件文件夹」「重载插件」。

事件里还有一个 `tier_up`（v2.0.5 新增）：亲密度跨过 20/50/80 时发出，`payload = {"tier": "INTIMACY_TIER_1", "value": 21.0}`，可以拿来自定义升级庆祝。插件在事件里再 `emit` 不会无限套娃，第二次会被挡掉。

自带两个示例：**整点报时**（`on_tick` 看小时变了就说一句 + 伸懒腰，菜单里有「现在几点」）、**久坐提醒**（默认 45 分钟提醒一次，时长存在插件自己的 `settings.json` 里，菜单能 ±15 分钟；猫在睡觉时暂停，喂鱼会重置计时）。完整的 API 说明见 `plugins/README.md`。

## 配置

`Gneko_config.json` 缺项自动补默认值，未知项启动时提示并忽略。常用项：

| 键 | 默认 | 说明 |
| --- | --- | --- |
| `SKIN` | `classic` | 皮肤名，见上文「皮肤」；`classic` = 原版素材 |
| `SKINS_DIR` | `skins` | 皮肤根目录，相对路径按程序目录算 |
| `SPRITE_FOLDER` | `Gneko_png` | `classic` 用的原版素材目录 |
| `SCALE` | `2` | 像素放大倍数（2 = 64×64） |
| `BASE_SPEED` | `1.4` | 基础速度 |
| `AUTO_SCALE_HIDPI` | `false` | 按系统 DPI 自动放大 |
| `CHASE_TRIGGER_DIST` | `220` | 多远开始追 |
| `CHASE_MAX_SPEED_MULT` | `2.6` | 追捕最高提速 |
| `CHASE_CATCH_DIST` | `16` | 多近算"抓住" |
| `INTEREST_FLOOR` | `45` | 鼠标在附近时的兴趣值下限 |
| `FLING_MIN_SPEED` | `900` | 甩飞起步手速（px/s） |
| `MOUSE_CURSOR_ENABLE` | `true` | 追捕时换老鼠光标 |
| `FEED_ENABLE` | `true` | 喂食与饥饿度总开关 |
| `HUNGER_DECAY_PER_MIN` | `4.0` | 每分钟掉多少饥饿度 |
| `FEED_HUNGER_GAIN` | `30.0` | 吃一条鱼回多少 |
| `HUNGER_LOW` | `30.0` | 低于此值开始喊饿 |
| `INTIMACY_ENABLE` | `true` | 亲密度总开关 |
| `INTIMACY_DECAY_PER_DAY` | `5.0` | 每天不理会掉多少亲密度 |
| `INTIMACY_PER_FEED` | `3.0` | 吃一条鱼涨多少 |
| `INTIMACY_TIER_1/2/3` | `20/50/80` | 三档解锁线 |
| `TRINKET_COOLDOWN_MS` | `120000` | 叼完一次小东西的冷却 |
| `PLUGINS_ENABLE` | `true` | 插件总开关 |
| `PLUGIN_DIR` | `plugins` | 插件目录（相对程序目录） |
| `PLUGIN_FAIL_LIMIT` | `5` | 单个插件连续出错几次自动停用 |
| `PLUGINS_DISABLED` | `[]` | 被关掉的插件名单（菜单里开关时自动写） |
| `CLICK_THROUGH` | `false` | 穿透点击 |
| `SINGLE_INSTANCE` | `true` | 只允许跑一只猫（再启动会提示并退出） |
| `IDLE_AWARE_ENABLE` | `true` | 人走开检测（Windows 空闲时间，Linux 上无效） |
| `IDLE_SLEEP_SEC` | `180` | 多久没键鼠输入算“走开”，猫就自己睡 |
| `TRAY_ENABLE` | `true` | 右下角托盘图标（菜单里也能开关） |
| `WINDOW_PERCH_ENABLE` | `true` | 爬窗口总开关（菜单里也能开关） |
| `WINDOW_PERCH_CHANCE` | `0.12` | 每次发呆时决定去爬的概率 |
| `WINDOW_PERCH_SPEED_MULT` | `1.4` | 爬窗口时的速度倍率 |
| `WINDOW_PERCH_SIT_MIN_MS` / `MAX_MS` | `4000` / `11000` | 蹲在标题栏上待多久 |
| `WINDOW_PERCH_COOLDOWN_MS` | `25000` | 爬完一次的冷却 |
| `WINDOW_PERCH_GRAVITY` | `1600.0` | 掉下来时的重力加速度 |
| `ENABLE_MULTICAT_NET` | `true` | 多猫联机（UDP 58231） |

完整列表见 `Gneko.py` 顶部的 `DEFAULT_CONFIG`。

## 命令行

```bash
py -3 Gneko.py --debug            # 打印状态日志
py -3 Gneko.py --scale 3          # 临时 3 倍
py -3 Gneko.py --skin orange      # 临时换成橘猫皮肤
py -3 Gneko.py --list-skins       # 列出所有可用皮肤
py -3 Gneko.py --selftest 10      # 跑 10 秒自动退出（排查用）
py -3 Gneko.py -c other.json      # 指定配置
py -3 Gneko.py --restore-cursor   # 只把系统光标恢复成默认箭头
py -3 Gneko.py --allow-multi      # 无视单实例限制，硬开第二只
```

## 项目结构

```
.
├─ Gneko.py             # 全部代码，单文件（中文注释）
├─ Gneko_en.py          # 同一份代码的纯英文版：注释、文档字符串、日志、菜单全英文
├─ Gneko_png/           # 原版 33 帧猫 + mouse.png 光标
├─ skins/               # 9 套预制皮肤，每套一份完整素材包
│  ├─ orange/  gray/  pink/  mint/  sky/
│  └─ lavender/ coffee/ snow/ black/
├─ plugins/             # 插件目录（自带整点报时、久坐提醒两个示例）
├─ README.md            # 中文说明
├─ README.en.md         # English version
├─ docs/preview.png     # README 预览图
├─ docs/skins_preview.png  # 皮肤对照图
├─ docs/gneko.ico       # 应用图标（由 awake.png 生成，打包 + 托盘都用它）
├─ tools/make_preview.py   # 生成预览图
├─ tools/make_skins.py     # 从 Gneko_png 生成各套皮肤
├─ tools/build_exe.ps1     # 一键打包单文件 exe
├─ requirements.txt
└─ LICENSE
```

## 素材

`Gneko_png/` 下 32×32 PNG，按文件名自动归类：

- `up1/up2`、`upleft1/2`、`dwleft1/2` … → 行走（`1/2` 是两帧动画）
- `utogi / dtogi / ltogi / rtogi` → 贴边磨爪
- `kaki1/2` → 舔毛，`sleep1/2` → 睡觉，`jare2` → 玩耍
- `awake`、`mati2`、`mati3` → 发呆，`pet` → 被抚摸
- `mouse.png` → 追捕时的鼠标光标
- `text.png`、`no.png` 这类光标包图标会在加载时跳过，不会当成动作帧

新增素材按同样命名丢进去，右键「重载素材」即可生效。原版 `mati` / `pet` 是白底的，
加载时会自动把**与边缘连通**的白底抠掉（肚子里的白保留），不会露白方块。

## 常见问题

**偶尔显示成白方块？** 说明素材是白底版，已内置自动抠底；非纯白背景不会被处理。

**光标还是老鼠？** 被强杀时来不及还原，执行 `py -3 Gneko.py --restore-cursor`。

**右键菜单以前是一块白板？** 那是 Windows 原生 `tk.Menu` 在某些主题/DPI 组合下画不出内容（本项目作者那台机器上必现，v2.0.1 起已修）。现在右键菜单是自绘的：一个置顶 `Toplevel` + `Label` 拼出来，配色跟桌宠一致，点菜单外面任意位置或按 `Esc` 收起。

**被别的窗口盖住？** 本项目用 `WS_EX_LAYERED | WS_EX_TOOLWINDOW` + `SetWindowPos` 置顶，某些全屏独占游戏会强制覆盖，属正常现象。

**开了两只猫互不理睬？** 检查防火墙是否拦了 UDP 58231。

## AI 生成说明

本项目的代码主体（`Gneko.py` 及 `tools/make_preview.py`）由 AI 辅助生成：由作者提出需求、约束与调试反馈，AI 负责撰写和迭代代码，作者负责在真实 Windows 环境上运行验证、修 bug 和定稿。

需要说明的几点：

- **代码**：AI 生成 + 人工实测修正。所有行为均在 Windows 10/11 实机跑过，但不排除仍存在未覆盖的边界情况。`Gneko_en.py` 是同一份代码的英文翻译版，不是另一套实现
- **素材**：`Gneko_png/` 下的像素猫和 `mouse.png` 全部来自 oneko 原版（public domain），**非 AI 生成**；`skins/` 里的各套皮肤是 `tools/make_skins.py` 对同一批原始像素画做的自动换色，也不是 AI 画的图，版权与署名见下方「致谢」
- **文档**：本 README 与 `README.en.md` 由 AI 起草，经作者核对后提交
- **许可证**：代码采用 MIT，可自由使用、修改、再发布；若你二次分发，建议保留本节说明

如果你在 fork 或改造后遇到问题，欢迎在 Issues 里反馈。

## 致谢

- 猫素材来自 oneko（Tatsuya Kato 1990 年的 X11 版本；猫图由 Juan Gotoh 绘制，Masayuki Koba 转成 X11 位图）。Debian 的版权文件将其列为 public domain
- 老鼠光标取自 oneko 的 `mouse_cursor.xbm`（17×12，热点 8,7）

## 许可

代码 MIT，详见 [LICENSE](LICENSE)；素材署名与授权见上文「致谢」。
