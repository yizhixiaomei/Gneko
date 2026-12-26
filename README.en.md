# Gneko

A pixel cat that lives on your Windows desktop. It wanders, plays with you, chases your cursor — and if you pick it up and fling it, it flies.

Based on Linux Oneko (the 1990 X11 desktop cat), rewritten with tkinter + Win32 APIs.

[简体中文](README.md) | **English**

![preview](docs/preview.png)

![platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6)
![python](https://img.shields.io/badge/python-3.9%2B-3776AB)
![deps](https://img.shields.io/badge/deps-Pillow%20only-2F6F4E)
![license](https://img.shields.io/badge/license-MIT-green)

## Features

- **True transparency**：Win32 layered window + color key (`#ff00ff`) — no white boxes, and transparent areas are click-through
- **Crisp pixels**：integer nearest-neighbour upscaling + per-process DPI awareness; switch between 1x–6x at any time
- **8-direction walking**：reuses `upleft / upright / dwleft / dwright` sprites so diagonal movement looks natural
- **Adaptive frame rate**：~24 ms per frame while walking, 55 ms while idling or sleeping
- **Chases you**：the further away you are, the faster it runs (up to 2.6×); it "catches" you within 16 px of the cursor and celebrates. Flicking the mouse quickly excites it more; it only loses interest when you really stop moving
- **Fling**：grab it and flick — it flies with inertia, bounces off screen edges, and is briefly stunned on landing
- **Multi-cat networking**：UDP position broadcast — run two instances and they chase each other; a closed instance is forgotten after 2.5 s
- **Stays out of your way**：click-through mode (`Ctrl+Alt+G` toggles it)
- **Only one cat**：single-instance lock (v2.0.5) — double-clicking twice won't stack two cats; `--allow-multi` bypasses it
- **Knows when you leave**：3 minutes of no input and it curls up to sleep; move the mouse or keyboard and it wakes and stretches (v2.0.6)
- **Tray resident**：a tray icon; left click calls it to your cursor, right click opens the same menu, plus a one-click autostart toggle (v2.0.6)
- **Climbs windows**：now and then it climbs onto the title bar of the window you are using, follows it around, and drops off (with gravity) when you switch windows or it gets bored (v2.0.7)
- **Tunable**：50+ behaviour parameters in `Gneko_config.json`
- **9 preset skins**：orange, gray, pink, mint, sky, lavender, coffee, snow, ink — switch from the right-click menu

## Skins

Every folder under `skins/` is a complete sprite pack (recoloured frames + `mouse.png`) using exactly the same file-name rules as `Gneko_png`.

| Name | Look | Name | Look |
| --- | --- | --- | --- |
| `orange` | orange tabby tint | `lavender` | lavender |
| `gray` | silver gray | `coffee` | coffee brown |
| `pink` | pink | `snow` | snow white |
| `mint` | mint green | `black` | ink black |
| `sky` | sky blue | `classic` | original B&W (`Gneko_png`) |

![skins](docs/skins_preview.png)

Three ways to switch:

1. **Right-click → 皮肤 (Skins)**, pick one — applied instantly and written back to the config
2. Set `"SKIN": "orange"` in `Gneko_config.json` and restart
3. Try it from the CLI: `py -3 Gneko.py --skin snow`

`SKIN` set to `classic` (or empty) uses `SPRITE_FOLDER` (default `Gneko_png`). Any other value looks for `SKINS_DIR/skins/<name>/`; a missing or empty folder falls back to `classic` with a warning.

### Making your own skin

The original pixel art uses just two colours — **solid black body + white rim**, so a skin is basically a two-colour swap.

```bash
# 1. add an entry to the SKINS dict in tools/make_skins.py: (label, body, rim)
# 2. regenerate all skins
py -3 tools/make_skins.py
```

Or copy `skins/orange` to a new folder and repaint the PNGs by hand. Keep the naming pattern (`up1`, `dwleft2`, `sleep1`, `utogi`, …) and they will be picked up; the minimum viable skin is `right1`/`right2` plus one `awake` frame — anything missing falls back automatically.

## Download

Prefer not to set up Python? Grab the packaged files from the [Releases](https://github.com/yizhixiaomei/Gneko/releases) page:

- `Gneko-vX.Y.Z-windows-x64.exe` — **standalone single-file build**, no Python needed (about 20 MB); just double-click
- `Gneko-vX.Y.Z-source.zip` — full source, sprites and all nine skins
- `Gneko-cursor-pack.zip` — the Windows pixel-cat cursor pack (`.cur` / `.ani` plus a one-click installer)
- `SHA256SUMS.txt` — SHA256 digests for all three archives

To confirm you really got the original build, hash the file after downloading and compare it with the table in the release notes (or `SHA256SUMS.txt`):

```powershell
Get-FileHash ".\Gneko-vX.Y.Z-windows-x64.exe" -Algorithm SHA256
```

On first launch the exe writes `Gneko_config.json`, `Gneko.log` and `Gneko_crash.log` (only filled in on crashes) **next to itself**. Right-click menu, skin switching and CLI flags all behave exactly like the source version.

## Requirements

Running from source needs:

- **Windows 10 / 11** (Win32 layered windows + system cursor APIs), or **Linux (X11)**
- Python 3.9+ with tkinter
- [Pillow](https://python-pillow.org/) (the only third-party dependency)

The prebuilt exe from Releases needs nothing installed — any 64-bit Windows 10/11 will do.

## Linux

The Linux build is the very same `Gneko.py`, switching platform code on `sys.platform` — there is no second source tree to maintain.

```bash
sudo apt install python3-tk python3-pil fonts-noto-cjk   # Debian / Ubuntu
./linux/gneko                                            # run it
./linux/install.sh                                       # install into ~/.local (launcher + menu entry)
./linux/install.sh --autostart                           # plus login autostart
./linux/uninstall.sh                                     # remove (keeps config and sources)
```

On Fedora use `sudo dnf install python3-tkinter python3-pillow`, on Arch `sudo pacman -S tk python-pillow`.

### How Linux differs from Windows

| Feature | Windows | Linux |
| --- | --- | --- |
| Transparency | colour key (`transparentcolor` + layered window) | **X11 SHAPE**, window clipped to the cat's outline per frame — the gaps hold no pixels at all |
| Click-through | `WS_EX_TRANSPARENT` | SHAPE input region cleared; same effect |
| Mouse cursor swap | `SetSystemCursor` (global) | no cross-desktop API, **skipped** (one line in the log) |
| Always-on-top / borderless | `overrideredirect` + `SetWindowPos` | `overrideredirect` + `-topmost`, cooperating with the WM |
| Esc / `Ctrl+Alt+G` | `GetAsyncKeyState` | `XQueryKeymap` read globally — no focus needed, no key grabbing |
| Config & log | next to the program | XDG: `~/.config/gneko/`, `~/.local/state/gneko/` |
| Screen bounds | multi-monitor + taskbar work area | whole screen (per-DE `_NET_WORKAREA` semantics differ too much to trust) |
| CJK font | ships with the OS | picks Noto Sans CJK / WenQuanYi automatically, warns if none |

Known limits:

- **X11 only** (including XWayland). Under native Wayland Tk cannot use SHAPE, so the window falls back to a rectangle.
- No compositor needed — SHAPE clips on the X server.
- The system cursor is not replaced, so the pointer stays a normal arrow (the little mouse cursor is a Windows-only extra).


## Quick start

```bash
git clone <this-repo> gneko
cd gneko
pip install -r requirements.txt
```

Double-click `Gneko.py`, or:

```bash
pyw -3 Gneko.py          # no console (recommended for daily use)
py -3 Gneko.py           # with console, easier for debugging
```

`Gneko_config.json` is generated on first launch, and the log goes to `Gneko.log` (`pythonw` has no console, so all exceptions land there). Both files are already listed in `.gitignore`.

### English source

`Gneko_en.py` is a fully English copy of the same code: **comments, docstrings, log output, right-click menu, speech lines and CLI help are all in English**, and the logic is identical to `Gneko.py` (verified node by node through the AST — the only difference is one fewer Chinese alias in the skin alias list).

```bash
py -3 Gneko_en.py             # English build
py -3 Gneko_en.py --skin snow # same CLI arguments
```

Both files share the same `Gneko_config.json` and `skins/` folder, so you can run either without them fighting. If you fork the project, translate the comments along with the Chinese file — the two stay structurally identical.

## Building the exe

To hand it to someone without Python, run this from the repository root:

```powershell
pwsh -File tools\build_exe.ps1                                    # Chinese build -> dist\Gneko.exe
pwsh -File tools\build_exe.ps1 -Entry Gneko_en.py -Name Gneko-en  # English build
```

The script first regenerates `docs/gneko.ico` from `awake.png`, then calls PyInstaller to produce a **single-file, console-free** exe (about 20 MB; the first launch takes a second or two to unpack).

Two details in the packaging logic must survive any refactor:

- Sprites (`Gneko_png/`, `skins/`) are embedded in the exe and unpacked to a temp dir at runtime, so the code looks them up through `ASSET_ROOT` (i.e. `sys._MEIPASS`);
- Config and log must land in the **user's folder**, so when frozen `APP_DIR` resolves to the directory holding `sys.executable` — otherwise settings would be written into the temp dir and vanish on exit.

## Controls

| Action | Effect |
| --- | --- |
| Left-drag | Pick it up and drop it anywhere; it may scratch at the nearest edge afterwards |
| Flick | Release faster than 900 px/s and it flies with inertia, bouncing off screen edges |
| Double-click | Spin in place for 3 seconds |
| Right-click | Menu: scale / speed / skins / follow / bubbles / click-through / sleep / come to cursor / reload sprites / quit |
| Click anywhere | Raises its "interest", so it comes over sooner |
| `Ctrl+Alt+G` | Toggle click-through |
| `Ctrl+Alt+L` | Take out / put away the laser pointer |
| `Ctrl+Alt+F` | Feed it a fish |
| Tray left click | Calls the cat over to the cursor (Windows) |
| Tray right click | Opens the same menu (Windows) |
| `Esc` | Quit |

> While click-through is on you can't click the cat itself — press `Ctrl+Alt+G` first, then right-click.

Changes are written back to `Gneko_config.json`.

## Behaviour

State machine: `idle / walk / pet / scratch / groom / sleep / play / avoid / sit_approach / sit_cursor / spin_action / flung / flip / jump / stretch / dizzy`

While idling it now puts on a show: flip over (`flip`, squashed then rolled over), hop (`jump`, the window follows a 22px parabola), stretch (`stretch`), and get dizzy after being flung (`dizzy`). These add **no new art**: every frame is derived from the `awake` frame at runtime (resize/flip/slight rotation) and cached in `SpriteBank.variant()`, so the cost is paid once. The window shape mask goes through `_prepare()` as well, so the XShape outline follows.
Right-click menu: `Spin around / Flip over / Hop / Stretch`; the dizzy one only fires by chance after a fling.

**Petting**: hold the mouse still on the cat and after `PET_PURR_MS` (0.6 s) it starts purring — a bubble says "purrr~" and it rubs gently side to side; those 14 frames are small rotations computed from the `awake` frame, so no extra art. Keep holding until `PET_HAPPY_MS` (3.8 s) for a "meow~". Only a quick brush past (shorter than `PET_POKE_MS`, 0.22 s) earns a "stop poking me". Purring also bumps its interest, so it is more willing to play right after. Set `PET_ON_HOVER` to false to disable the whole interaction.

**Laser pointer**: pick it from the right-click menu or press `Ctrl+Alt+L`. The dot follows your mouse - your mouse *is* the pen: point anywhere and the dot lands there (a `LASER_OFFSET`-pixel nudge to the lower right of the pointer so the arrow does not cover it), with a bit of spring inertia: flick fast and it lags slightly, stop and it settles back with a small overshoot, and it bounces off the screen / work-area edges. The dot lives in its own always-on-top window (colour-key transparency plus `WS_EX_TRANSPARENT` click-through on Windows, a circular XShape mask on Linux) so it never swallows your clicks. Once it appears the cat treats it as prey: energy and interest decay are ignored, no coy trailing, plus an extra speed boost (`LASER_CHASE_SPEED_MULT`) and no slow-down or target smoothing near the dot - without that it could never catch a moving target. Each catch knocks the dot away and the mouse pulls it right back, so the chase keeps going; after `LASER_MAX_CATCH` catches, or `LASER_LIFETIME_SEC` seconds, the round ends. `LASER_FOLLOW_SPEED` (1600 px/s by default) caps how fast the dot can trail the cursor.

Chasing has four personalities; a sub-mode sticks for 0.9–2.6 s instead of being re-rolled every frame (so its path doesn't jitter):

| Sub-mode | Behaviour |
| --- | --- |
| `chase_normal` | Charges straight at the cursor |
| `chase_follow` | Keeps 90–140 px behind |
| `chase_shy` | Backs off when too close (only right after a catch, or when tired) |
| `chase_pounce` | Accelerated pounce when interest is high |

The cat has stamina: chasing drains it, idling and sleeping restore it, and below a threshold it stops chasing.

It closes in and stops instead of circling: `chase_follow` walks right up to about 70 px and holds, and `chase_shy` backs off to the 65 px ring and holds there too (it used to shove itself out and walk back every frame, which looked like being stuck at one distance forever). And if the cat happens to be sitting by your cursor (`sit_cursor`) when you drop a fish or light the laser pointer, it gets up and goes for it instead of staring at it until `SIT_MAX_DURATION` runs out.

While chasing, the system arrow cursor is swapped for oneko's original mouse icon (`Gneko_png/mouse.png`, 17×12, hotspot 8,7). It works by temporarily replacing `IDC_ARROW` via `CopyIcon` + `SetSystemCursor`, so it applies to the whole desktop without affecting I-beam cursors. The cursor is restored when the cat stops chasing, when you pick it up, or when the app exits. If it ever gets killed before restoring, run `py -3 Gneko.py --restore-cursor`.

**Feeding and hunger**: right-click the cat and pick `Feed it a fish`, or press `Ctrl+Alt+F` — a small fish drops just below the cursor (its own 32×20 always-on-top window, drawn in code with PIL rather than added as a new art asset). The cat heads straight for it, skipping the random mid-walk pauses, at `FEED_CHASE_SPEED_MULT` (1.9×) its normal pace. Within `FEED_EAT_DIST` (16 px) it gulps it down, says "yum!", hops once, and regains `FEED_HUNGER_GAIN` (30; 20% more if it was below `HUNGER_LOW`). An ignored fish disappears after 30 seconds.

Hunger is a live stat: it drops `HUNGER_DECAY_PER_MIN` (4 points) per minute. Below `HUNGER_LOW` (30) the cat keeps muttering "hungry...", and below `HUNGER_WEAK` (5) it walks at 60% speed on weak legs. Feed it above `FEED_FULL_LINE` (95) and it refuses with "too full". Hunger and its timestamp are saved in `Gneko_config.json` (`HUNGER` / `HUNGER_TS`), so time spent with the app closed still counts: on restart the elapsed minutes are deducted — leave it for a day and it will greet you already hungry. `FEED_ENABLE` turns the whole thing off.

**Intimacy (new in v2.0.3)**: 0–100, slow to build and very slow to lose. Eating a fish gives +3 (`INTIMACY_PER_FEED`), a purr gives +2 (`INTIMACY_PER_PURR`), catching the red dot +1 (`INTIMACY_PER_CATCH`), catching up to the cursor +0.5 (`INTIMACY_PER_FOLLOW`). Neglect costs `INTIMACY_DECAY_PER_DAY` (5 points) per day, including the time the app was closed — a day away costs 5 points, never the whole bar.

The three unlock tiers change *behaviour only*; no new art, no achievement popups:

| Intimacy | Behaviour |
| --- | --- |
| 20 | Clingier: the chance of curling up next to your cursor when it stops rises from a fixed 10% to about 35% |
| 50 | Watches you: when you switch foreground windows it walks a few steps toward that window and sits (probed every 0.9 s, only while idle or walking, never interrupting a chase or a meal) |
| 80 | Brings trinkets: now and then (about once a minute) it fetches a little blue bead from the screen edge, drops it next to your cursor with "For you"; the bead fades after 9 s and the next fetch waits 120 s |

The upper part of the right-click menu has a thin "Intimacy 42 / 100" progress bar with a line underneath listing what is unlocked and how far the next tier is. `INTIMACY_ENABLE` turns growth, decay and the menu bar off together.

**Crash guard (new in v2.0.3)**: the only goal is that the cat must never vanish silently.

- Uncaught exceptions on the main thread and on worker threads are written to `Gneko_crash.log` with version, Python version, platform, time and traceback; the file rotates itself once it passes 256 KB.
- A failing animation frame no longer kills the pet: the error is logged, state is reset to a safe place (stop chasing, drop any fish or bead, back to idle) and the loop continues; only 15 consecutive failures stop the loop, and before that it says "something feels off..." and writes a crash entry. The **right-click menu stays usable**, so you can still quit normally.
- Exceptions inside Tk callbacks are counted separately and warned about only once, so they can never flood the loop.
- The startup banner now prints the real version (`v2.0.6`) and matches the version recorded in the crash log, so a bug report maps to a specific build.

**It knows when you leave (new in v2.0.6)**: every half second it asks the system for the idle time (`GetLastInputInfo`). After 3 minutes without keyboard or mouse input (`IDLE_SLEEP_SEC`) the cat curls up and sleeps; the moment you touch anything it wakes, stretches and says "You are back". Its own timers don't wake it while you're away, so it really behaves like it is keeping you company. Plugins get `away` / `back` events, and `api.idle` tells them how many seconds you have been away. Linux has no such system call, so the feature disables itself there.

**Tray icon and autostart (new in v2.0.6)**: a small cat head (`docs/gneko.ico`) sits in the notification area.

- Left click brings the cat to the cursor;
- Right click opens exactly the same menu the cat does (size, skins, toggles, plugins);
- The "Tray icon" and "Start with Windows" toggles in that menu apply immediately. Autostart only writes the per-user `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` value — no administrator rights — and turning it off deletes it cleanly.

**Climbing windows (new in v2.0.7)**: when idle it looks at the window you have in front. If that window is wide and tall enough and its title bar is actually on screen, it has a 12% chance (`WINDOW_PERCH_CHANCE`) of deciding to climb up.

- It walks to the window's lower-left corner first, then climbs up along the title bar at 1.4× walking speed (`WINDOW_PERCH_SPEED_MULT`), so you really see it move step by step;
- Once on the bar it sits down for 4–11 seconds (`WINDOW_PERCH_SIT_MIN_MS` / `MAX_MS`), shuffling a little left and right as if looking for a comfortable spot;
- It follows the window if the window moves. If you switch to another window (Alt+Tab) or it has sat long enough, it **falls with gravity** (`WINDOW_PERCH_GRAVITY`), gets stunned on landing, then gets up;
- Each climb has a 25-second cooldown (`WINDOW_PERCH_COOLDOWN_MS`). The right-click menu has a "Climb windows" toggle if you don't want it;
- Full-screen or maximized windows flush with the top edge are skipped (the title bar is off screen, so the cat would be invisible up there). Plugins get a `perch` event.

## Plugins (new in v2.0.4)

Every folder under `plugins/` is one plugin (a packaged build copies the bundled samples next to the exe on first run, so you can edit them freely):

```
plugins/
└─ my_plugin/
   ├─ plugin.json   # name / title / version / author / description
   └─ plugin.py     # logic
```

All four functions in `plugin.py` are optional: `on_load(api)`, `on_tick(api, dt_ms)`, `on_event(api, name, payload)`, `menu_items(api)`. Events: `feed`, `eat`, `catch` (`payload["kind"]` is `laser`/`cursor`), `pet`, `sleep`, `drag_end`, `shutdown`.

`api` is deliberately **read-only state plus an allowlist of actions** — plugins never get the `GnekoPet` object, so they cannot touch rendering, windows or the save format:

| What you can do | Details |
| --- | --- |
| Read state | `state`, `pos`, `size`, `scale`, `bounds`, `hunger`, `intimacy`, `energy`, `counters`, `chasing`, `laser_on`, `snack_on`, `cursor`, `uptime`, `lang`, `config(key)` |
| Change behaviour | `say` (3-second throttle), `jump_to(x, y)` (target point only), `do_action("flip"/"jump"/"stretch"/"spin")`, `go_sleep`, `wake_up`, `feed_at(x, y)`, `add_intimacy(n)` |
| Store its own data | `settings` (`settings.json` inside the plugin folder, read/write, `{}` when absent), `save_settings()` writes it back |
| Log | `log("...")`, prefixed with `[plugin]` in `Gneko.log` |

Each hook has its own try/except: **5 consecutive** failures in one plugin (`PLUGIN_FAIL_LIMIT`) disable it automatically with a "a plugin gave up" line, while the rest keep running; the traceback goes to both `Gneko.log` and `Gneko_crash.log`. The "Plugins" group in the right-click menu toggles each plugin live (saved to `PLUGINS_DISABLED`), plus "Open plugins folder" and "Reload plugins".

There is also a `tier_up` event (new in v2.0.5): fired when intimacy crosses 20/50/80, with `payload = {"tier": "INTIMACY_TIER_1", "value": 21.0}`. Emitting an event from inside an event handler is blocked on the second level, so plugins cannot loop themselves to death.

Two samples ship with it: **hourly_chime** (speaks when the hour changes, plus a "what time is it" menu item) and **sit_reminder** (45-minute nudge, the interval lives in its own `settings.json` and the menu can nudge it by ±15 minutes; paused while the cat sleeps, reset by feeding). Full API notes: `plugins/README.md`.

## Configuration

Missing keys in `Gneko_config.json` are filled with defaults; unknown keys are reported and ignored at startup. Common ones:

| Key | Default | Meaning |
| --- | --- | --- |
| `SKIN` | `classic` | Skin name; `classic` = original sprites |
| `SKINS_DIR` | `skins` | Root folder for skins (relative to the program folder) |
| `SPRITE_FOLDER` | `Gneko_png` | Sprite folder used by `classic` |
| `SCALE` | `2` | Pixel upscaling factor (2 = 64×64) |
| `BASE_SPEED` | `1.4` | Base movement speed |
| `AUTO_SCALE_HIDPI` | `false` | Scale automatically from system DPI |
| `CHASE_TRIGGER_DIST` | `220` | Distance at which chasing starts |
| `CHASE_MAX_SPEED_MULT` | `2.6` | Maximum chase speed-up |
| `CHASE_CATCH_DIST` | `16` | Distance that counts as "caught" |
| `INTEREST_FLOOR` | `45` | Interest floor while the cursor is nearby |
| `FLING_MIN_SPEED` | `900` | Minimum release speed for a fling (px/s) |
| `MOUSE_CURSOR_ENABLE` | `true` | Swap in the mouse cursor while chasing |
| `FEED_ENABLE` | `true` | Master switch for feeding and hunger |
| `HUNGER_DECAY_PER_MIN` | `4.0` | Hunger points lost per minute |
| `FEED_HUNGER_GAIN` | `30.0` | Hunger restored by one fish |
| `HUNGER_LOW` | `30.0` | Below this it starts complaining |
| `INTIMACY_ENABLE` | `true` | Master switch for intimacy |
| `INTIMACY_DECAY_PER_DAY` | `5.0` | Points lost per day of neglect |
| `INTIMACY_PER_FEED` | `3.0` | Gain per fish eaten |
| `INTIMACY_TIER_1/2/3` | `20/50/80` | The three unlock tiers |
| `TRINKET_COOLDOWN_MS` | `120000` | Cooldown after fetching a trinket |
| `PLUGINS_ENABLE` | `true` | Master switch for plugins |
| `PLUGIN_DIR` | `plugins` | Plugin folder (relative to the program folder) |
| `PLUGIN_FAIL_LIMIT` | `5` | Consecutive failures before a plugin is disabled |
| `PLUGINS_DISABLED` | `[]` | Disabled plugin names (written by the menu toggles) |
| `CLICK_THROUGH` | `false` | Click-through mode |
| `SINGLE_INSTANCE` | `true` | Allow only one cat; a second launch shows a hint and quits |
| `IDLE_AWARE_ENABLE` | `true` | Away detection (Windows idle time; no effect on Linux) |
| `IDLE_SLEEP_SEC` | `180` | Seconds without input before the cat naps |
| `TRAY_ENABLE` | `true` | Tray icon in the notification area (also toggleable in the menu) |
| `WINDOW_PERCH_ENABLE` | `true` | Master switch for window climbing (also in the menu) |
| `WINDOW_PERCH_CHANCE` | `0.12` | Probability of deciding to climb on each idle decision |
| `WINDOW_PERCH_SPEED_MULT` | `1.4` | Speed multiplier while climbing |
| `WINDOW_PERCH_SIT_MIN_MS` / `MAX_MS` | `4000` / `11000` | How long it sits on the title bar |
| `WINDOW_PERCH_COOLDOWN_MS` | `25000` | Cooldown after each climb |
| `WINDOW_PERCH_GRAVITY` | `1600.0` | Gravity while falling off |
| `ENABLE_MULTICAT_NET` | `true` | Multi-cat networking (UDP 58231) |

The full list lives in `DEFAULT_CONFIG` at the top of `Gneko.py`.

## Command line

```bash
py -3 Gneko.py --debug            # print state logs
py -3 Gneko.py --scale 3          # temporary 3x size
py -3 Gneko.py --skin orange      # temporarily use the orange skin
py -3 Gneko.py --list-skins       # list all available skins
py -3 Gneko.py --selftest 10      # run 10 s then exit (for troubleshooting)
py -3 Gneko.py -c other.json      # use a different config file
py -3 Gneko.py --restore-cursor   # only restore the system cursor to default
py -3 Gneko.py --allow-multi      # ignore the single-instance lock, force a second cat
```

## Project layout

```
.
├─ Gneko.py             # all the code, single file (Chinese comments)
├─ Gneko_en.py          # English-only copy: comments, docstrings, logs and UI in English
├─ Gneko_png/           # original 33 cat frames + mouse.png cursor
├─ skins/               # 9 preset skins, each a full sprite pack
├─ plugins/             # plugins (two samples: hourly chime, sitting reminder)
│  ├─ orange/  gray/  pink/  mint/  sky/
│  └─ lavender/ coffee/ snow/ black/
├─ README.md            # Chinese version
├─ README.en.md         # English version
├─ docs/preview.png     # README preview
├─ docs/skins_preview.png  # skin reference sheet
├─ docs/gneko.ico       # app icon for packaging (generated from awake.png)
├─ tools/make_preview.py   # builds the preview image
├─ tools/make_skins.py     # generates the preset skins from Gneko_png
├─ tools/build_exe.ps1     # one-command single-file exe build
├─ requirements.txt
└─ LICENSE
```

## Sprites

32×32 PNGs in `Gneko_png/`, grouped automatically by filename:

- `up1/up2`, `upleft1/2`, `dwleft1/2` … → walking (`1/2` are the two animation frames)
- `utogi / dtogi / ltogi / rtogi` → scratching at edges
- `kaki1/2` → grooming, `sleep1/2` → sleeping, `jare2` → playing
- `awake`, `mati2`, `mati3` → idling, `pet` → being petted
- `mouse.png` → the mouse cursor used while chasing
- Cursor-pack icons such as `text.png` / `no.png` are skipped at load time and never treated as animation frames

Drop new sprites in with the same naming scheme and use "reload sprites" from the menu. The original `mati` / `pet` frames have a white background; at load time the **edge-connected** white is flood-filled away (white inside the cat is kept), so no white box ever shows up.

## FAQ

**It occasionally shows a white box?** That means a sprite is a white-background version — automatic background removal is built in, but only pure white is handled.

**The cursor is still a mouse?** It was killed before it could restore. Run `py -3 Gneko.py --restore-cursor`.

**The right-click menu used to be a blank white box?** That is Windows' native `tk.Menu` failing to paint its items under some theme/DPI combinations (reproducible on the author's machine; fixed in v2.0.1). The menu is now hand-drawn from a `Toplevel` full of `Label`s in the pet's own palette, and it closes when you click anywhere outside it or press `Esc`.

**Another window covers it?** It stays on top via `WS_EX_LAYERED | WS_EX_TOOLWINDOW` + `SetWindowPos`; some exclusive fullscreen games override that, which is expected.

**Two cats ignore each other?** Check whether your firewall blocks UDP 58231.

## AI-Generated Code Notice

The main body of this project (`Gneko.py` and `tools/make_preview.py`) was written with AI assistance: the author supplied the requirements, constraints and debugging feedback, while the AI drafted and iterated on the code. All final code was run, tested and corrected by the author on real Windows machines.

A few clarifications:

- **Code**: AI-generated, then manually tested and patched. Every behaviour has been exercised on Windows 10/11, though untested edge cases may remain. `Gneko_en.py` is an English translation of the same code, not a separate implementation
- **Art assets**: The pixel cat sprites in `Gneko_png/` and `mouse.png` all come from the original oneko (public domain) — **not** AI-generated. The `skins/` packs are recolours of that same original pixel art produced by `tools/make_skins.py`, not AI-drawn images. See Credits for attribution
- **Docs**: This README and `README.md` were drafted by AI and reviewed before committing
- **License**: Code is MIT — free to use, modify and redistribute. Keeping this notice in forks is appreciated

If you hit a problem after forking or modifying, feel free to open an Issue.

## Credits

- Cat sprites come from oneko (Tatsuya Kato's 1990 X11 version; artwork by Juan Gotoh, converted to X11 bitmaps by Masayuki Koba). Debian's copyright file lists them as public domain
- The mouse cursor is oneko's `mouse_cursor.xbm` (17×12, hotspot 8,7)

## License

Code is MIT — see [LICENSE](LICENSE). Sprite attribution and licensing are covered under Credits above.
