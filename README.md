<div align="center">

# TTY Engine

**A terminal rendering, physics and sound engine for Python.**

Build animated, interactive scenes out of text, with collisions, joints, lighting, FIGlet fonts, images and audio, using nothing but the standard library.

[![Python](https://img.shields.io/badge/python-3.8%2B-3776AB?logo=python&logoColor=white)](#requirements)
[![Status](https://img.shields.io/badge/status-alpha-orange)](#requirements)
[![License](https://img.shields.io/github/license/asard6348/tty-engine?color=blue)](LICENSE)
[![Platforms](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey)](#requirements)
[![Commits](https://img.shields.io/github/commit-activity/t/asard6348/tty-engine?label=commits)](https://github.com/asard6348/tty-engine/commits)
[![PyPI](https://img.shields.io/pypi/v/ttyengine?logo=pypi&logoColor=white)](https://pypi.org/project/ttyengine/)

[Getting started](#getting-started) ·
[Core concepts](#core-concepts) ·
[Guide](#guide) ·
[3D](#3d-and-extra-dimensions) ·
[Performance](#performance) ·
[Examples](#examples) ·
[Configuration](#configuration) ·
[Changelog](CHANGELOG.md) ·
[License](#license)

</div>

---

TTY Engine draws everything as styled text and updates the terminal once per frame. Objects are assembled from small components, which are attached automatically based on the keyword arguments you pass when creating them. A box of text becomes a physics body as soon as you give it a velocity, and a light source as soon as you give it a light.

- **No dependencies.** Image decoding (PNG, JPEG, GIF, BMP, PNM; many more when ffmpeg is installed), FIGlet text, the audio mixer and the terminal and input handling are all implemented in the standard library.
- **Component-based objects.** `transform`, `physics`, `pen`, `force`, `joint` and `light` cover position and style, collisions, drawing, area forces, linked bodies and lighting.
- **Rich text output.** Truecolor, transparency and fades, bundled FIGlet fonts, and image-to-text conversion.
- **Input and sound included.** Keyboard and mouse input with press, release and held states, plus a built-in mixer with a small synthesizer.
- **Simple structure.** Write a class (or just a function) with `start`, `update` and `final` methods, and hand it to `start()`.

<!--
Previews section is disabled until the recordings are ready.
To enable it, remove this comment's opening and closing markers and add a '[Previews](#previews) ·' link to the navigation above.
Replace the placeholders below with your own recordings.
Suggested layout: put the files in docs/previews/ and keep each one around 600-800 px wide.
If a preview needs a longer caption, add it in the cell under the image.

## Previews

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/previews/overview.gif" alt="Overview preview" width="100%"><br>
      <sub><b>Overview</b><br>Short description of this preview.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/previews/physics.gif" alt="Physics preview" width="100%"><br>
      <sub><b>Physics and joints</b><br>Short description of this preview.</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/previews/lighting.gif" alt="Lighting preview" width="100%"><br>
      <sub><b>Lighting</b><br>Short description of this preview.</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/previews/text-and-images.gif" alt="Text and images preview" width="100%"><br>
      <sub><b>Text, FIGlet and images</b><br>Short description of this preview.</sub>
    </td>
  </tr>
</table>
-->

## Contents

| Section | Topics |
|---|---|
| [Getting started](#getting-started) | [Requirements](#requirements) · [Installation](#installation) · [Quick start](#quick-start) |
| [Core concepts](#core-concepts) | [Structure](#structure) · [The frame loop](#the-frame-loop) · [Coordinates](#coordinates) · [Objects and components](#objects-and-components) · [Handles](#handles) · [Waiting, timers and tasks](#waiting-timers-and-tasks) |
| [Guide](#guide) | [Objects](#creating-changing-and-removing-objects) · [Text and images](#text-colors-fonts-and-images) · [Fades](#fades-and-smooth-movement) · [Input](#input) · [Physics](#physics) · [Humanoid figures](#humanoid-figures) · [Lighting](#lighting) · [Sound](#sound) · [Camera](#camera) · [Worlds and sessions](#worlds-and-sessions) · [Regions](#regions) · [Networking](#networking) |
| [3D and extra dimensions](#3d-and-extra-dimensions) | [Extra axes and sprites](#extra-axes-and-sprites) · [3D camera](#3d-camera) · [Raycasting](#raycasting-and-picking) · [Placing objects](#placing-objects-in-3d) · [Models](#models) · [Pathfinding](#camera-collision-and-pathfinding) · [Geometry](#geometry-on-every-axis) · [Collisions](#collisions-along-an-extra-axis) · [Exact decimals](#exact-decimal-coordinates) |
| [Performance](#performance) | [Native core](#native-core) · [Pure Python mode](#pure-python-mode) · [Native functions](#native-functions) · [Background loading](#background-loading) |
| [Debugging](#debugging) | [Debug window](#debug-window) · [Error reporting](#error-reporting) |
| [Examples](#examples) | Six complete programs |
| [Configuration](#configuration) | [Session settings](#session-settings) · [Environment variables](#environment-variables) |

## Getting started

### Requirements

- **Python 3.8 or newer.**
- **Windows, macOS or Linux**, in a terminal that supports ANSI escape sequences. Truecolor and the kitty keyboard protocol are used when the terminal offers them.
- **No required packages.** The optional [`keyboard` and `ffmpeg` extras](#optional-extras) add accurate key tracking, compressed-audio decoding and more image formats. The optional [native core](#native-core) needs a Rust toolchain only when pip has to build it.
- The project is in **alpha**, so APIs may still change. See the [changelog](CHANGELOG.md) for what changed in each release.

### Installation

```sh
pip install ttyengine
```

To get the latest unreleased changes, install straight from the repository:

```sh
pip install git+https://github.com/asard6348/tty-engine
```

To work on the engine itself, clone it and install in editable mode:

```sh
git clone https://github.com/asard6348/tty-engine
cd tty-engine
pip install -e .
```

The test suite runs with the standard library only:

```sh
python -m unittest discover -s tests
```

`ttyengine.__version__` reports the installed version.

#### Optional extras

| Extra | Command | What it adds |
|---|---|---|
| `keyboard` | `pip install "ttyengine[keyboard]"` | Key press and release tracking through the `keyboard` package, which makes `inp.held()` accurate. It needs root on Linux and macOS and is skipped over SSH. |
| `ffmpeg` | `pip install "ttyengine[ffmpeg]"` | A bundled ffmpeg for decoding compressed audio formats and image formats beyond PNG, JPEG, GIF, BMP and PNM (WebP, TIFF, TGA, AVIF, ...). An ffmpeg already on your `PATH` works too. |

Without the `keyboard` package the engine tries the kitty keyboard protocol, then its own operating-system key tracking, then plain terminal input. See [Input backends](#input-backends) for what that changes.

#### Manual setup

Most programs only need `start()`. Build the objects yourself when you need `Session` options such as `sound=False`, or several sessions and worlds:

```python
from ttyengine import Session

session = Session(sound=False)
world = session.World()
world.launch(main)
session.run()
```

### Quick start

```python
from ttyengine import start

class main:
    def start(self, scene, session):
        scene.obj().create('hello, tty', 5, -3)

        def quit():
            session.running = False
        session.inp.onpress('x', quit)

start(main)
```

Run it, and press `x` to exit. The text appears five columns from the left and three rows from the top, because `y` counts upward and the top of the screen is `0` (see [Coordinates](#coordinates)).

`start(*launch, **settings)` creates a `Session`, creates a `World` holding every handle you pass in, runs the session with your settings and returns a `Simulation`.

A launched handle can also be a plain function. It is treated as the handle's `start` method:

```python
from ttyengine import start

def main(scene, session):
    scene.obj().create('just a function', 2, -2)

start(main)
```

More complete programs are under [Examples](#examples).

## Core concepts

### Structure

```mermaid
flowchart TD
    A[Simulation] --> B[Session]
    B --> C["Terminal · Input · Sound · Compositor"]
    B --> D[World]
    D --> E[Scene]
    D --> F["Handles<br>(start / update / final)"]
    E --> G[Objects]
    G --> H["Components<br>(transform, physics, light, ...)"]
```

| Layer | Role |
|---|---|
| **Simulation** | The top-level container returned by `start()`. It exposes `sessions`, `worlds`, `handles` and `scenes`, and has `session()`, `world()`, `launch()`, `run()` and `stop()` for building more. |
| **Session** | Owns the terminal. It provides input (`session.inp`), sound (`session.sound`) and styling helpers (`session.style`, `session.styler`), and runs the main loop until `session.stop()` is called or `session.running` is set to `False`. |
| **World** | A scene together with the handles that drive it. A session can hold several worlds, which are composited into a single frame. |
| **Scene** | The simulated space: objects, gravity, camera, lights and the background color. |
| **Handle** | Your code. A class (or function) whose `start`, `update` and `final` methods are called by the world. |
| **Object** | A bag of components. Created with `scene.obj().create(...)`. |

### The frame loop

Every frame, each active world goes through the same steps:

1. **`update`** is called on every handle, highest `priority` first.
2. **`scene.tick()`** advances the simulation: physics, fades, joints and lights.
3. **`final`** is called on every handle, after the physics has settled.
4. The scene's pending changes are flushed and the **compositor** builds the frame, which is written to the terminal in a single synchronized update.

Use `update` for input and decisions, and `final` for anything that should react to where physics left things, such as a camera that follows an object.

The frame rate is controlled per scene through `scene.framerate` (60 by default, capped by `scene.maxframerate`). Physics advances one step per tick, so velocities are measured in cells per tick.

### Coordinates

- The origin `(0, 0)` is the **top-left** corner of the view.
- `x` grows to the **right**.
- `y` grows **upward**, so anything visible on screen below the origin has a negative `y`.
- The camera (`scene.camera.transform.x`, `scene.camera.transform.y`) is the world position of the top-left corner of the view.

```python
scene.obj().create('top-left corner', 0, 0)
scene.obj().create('three rows down', 0, -3)
```

Mouse positions are reported in terminal cells counted from the top-left. With the camera at its default position, a mouse cell `(x, y)` corresponds to the world position `(x, -y)`.

### Objects and components

An object starts out empty. `create()` looks at its keyword arguments, attaches the components that own them, and passes each value on. `transform` is always attached; the others are added the first time you use one of their settings.

| Component | Added when you pass | What it does |
|---|---|---|
| `transform` | always | Position, text, colors, opacity, rotation, flipping, shadow, visibility (`show`), drawing order (`z`) and whether spaces are drawn (`spaces`). |
| `physics` | `xvel`, `yvel`, `bounciness`, `gravity`, `friction`, `mass`, `phantom`, ... | Velocity, collisions, bouncing, friction and touch callbacks. |
| `pen` | `pen={...}` | Paints characters at a point relative to the object. Settings: `char`, `x`, `y`, `radius`, `shape`. |
| `force` | `force=...` or `force={...}` | Pushes other objects, optionally limited by a radius or a filter. Settings: `strength`, `affect`, `cap`, `position`, `radius`, `torque`, `shield`. |
| `joint` | `preset`, `joints`, `elasticity`, `kind`, `limit`, `target`, ... | Links objects together as a rope, rod, spring, hinge, slider or fixed joint. A pinned `ball` joint can also limit and motor the follower's rotation with `limit`, `target`, `gain` and `effort`. |
| `light` | `light=True` or `light={...}` | Turns the object into a light source. Settings: `color`, `alpha`, `radius`, `falloff`, `shadows`, `cone`, `direction`, `glow` and more. `scene.ambient` sets the base brightness. |
| `humanoid` | `humanoid={'parts': {...}}` | Builds a posable figure from a graph of parts, with the object as its root part. Settings: `parts`, `solid`, `physics`, `style`, `joints`, `poses`, `cycles`, `axis`, `elasticity`, `spaces`. |

Settings can be given flat, or grouped under the component's name. The two calls below are equivalent:

```python
scene.obj().create('x', 3, -4, bounciness=0.5, friction=0.1)
scene.obj().create('x', transform={'x': 3, 'y': -4},
                   physics={'bounciness': 0.5, 'friction': 0.1})
```

Some names are shared between components, such as `x`, `y` and `radius`, so `pen`, `force` and `light` are configured through their grouped form:

```python
scene.obj().create('*', 20, -6, light={'color': 'yellow', 'radius': 12})
scene.obj().create('@', 10, -6, force={'strength': 2, 'radius': 8})
scene.obj().create('+', 5, -2, pen={'char': '*', 'radius': 2})
```

### Handles

A handle may define any of `start`, `update` and `final`. Each one receives only the arguments it asks for, matched by parameter name:

| Name | Value |
|---|---|
| `scene` | The world's scene. |
| `session` | The running session, which gives you `session.inp`, `session.sound` and `session.running`. |
| `world` | The world that owns the handle. |
| `handle` | The handle itself, which can be paused or cancelled. |
| `sound` | Shortcut for `session.sound`. |
| `simulation` | The `Simulation`, for creating more sessions and worlds. |

A world's `scene.canvas` and `scene.view` (also available as `scene.canvas.width`, `scene.canvas.height`, `scene.view.width`, `scene.view.height`, `scene.view.x` and `(-scene.view.y)`) are filled in as soon as the world is created, using the terminal size, the session's `region` and the world's own `region`, so `start` and any code that runs before `session.run()` already sees the real values. They keep following the terminal while the session runs, unless `autoterm` or `autodim` is turned off. See [Regions](#regions).

```python
class main:
    priority = 5            # higher runs first within a frame (default 0)

    def start(self, scene):                 # once, when launched
        ...
    def update(self, scene, session):       # every frame, before physics
        ...
    def final(self, scene):                 # every frame, after physics
        ...
```

### Waiting, timers and tasks

A handle can pause its own code, or schedule code to run later, without stopping anything else. The frame loop, physics, rendering, input and the handle's other functions keep running. Request the `handle` argument like any other (see [Handles](#handles)).

**`handle.wait(duration, frames=False)`** suspends the function that calls it. The rest of that function runs once `duration` seconds have passed, or `duration` frames with `frames=True`:

```python
def final(self, scene, handle):
    if self.scored():
        self.reset_ball()       # runs now
        handle.wait(1)          # this function stops here for one second
        self.release_ball()     # runs one second later
```

**`handle.until(condition, timeout=None, frames=False)`** suspends until `condition()` returns true. It returns `True` when the condition was met and `False` when `timeout` ran out first:

```python
def start(self, handle, session):
    if not handle.until(lambda: session.inp.held('space'), timeout=5):
        print('nobody pressed space')
```

**`handle.after(delay, fn, frames=False)`** and **`handle.every(interval, fn, frames=False, delay=None)`** run `fn` later, once or repeatedly. `fn` receives the same arguments as `start`, `update` and `final` (`scene`, `handle` and so on, matched by name), and `every` first fires after `delay`, which defaults to `interval`. Both work from anywhere, including input callbacks and helper functions, and both return a `Task`:

```python
blink = handle.every(0.5, lambda scene: scene.obj().create('*', 2, -2))
handle.after(10, blink.cancel)
```

**`Task`** is one scheduled callback or one suspended function. It is created by `after` and `every`, or directly with `Task(handle, fn, delay=0.0, interval=None, frames=False)`, and `from ttyengine import Task` imports it. A task is cancelled the same way as a handle:

| Member | Meaning |
|---|---|
| `task.cancel()` | Stops the task. A function suspended in `wait` or `until` never runs the code after it, and a repeating task stops repeating. `world.cancel(task)` does the same. |
| `task.done` | `True` once the callback has finished (a repeating task never is). |
| `task.cancelled` | `True` after `cancel()`. |
| `task.result` | The return value of the last run. |

`handle.tasks` lists every live task of the handle: its timers and its suspended `start`, `update` and `final` calls. `handle.cancel()` cancels all of them, and cancelling one task leaves the handle and its other tasks running, so a "skip the cutscene" button is `for task in handle.tasks: task.cancel()`.

#### Things to know

- `start`, `update` and `final` each wait on their own. A `wait` in `final` does not stop `update`, so players can keep moving while the ball is held.
- While a function is waiting, the world does not call it again. It is called normally once it has finished.
- `start` can wait too. Its code resumes on the following frames, and a function used as a handle (see [Quick start](#quick-start)) can wait the same way.
- Write `wait` and `until` directly in `start`, `update`, `final` or the function you pass to `after` or `every`. Inside a helper they cannot suspend the caller: `wait` just sleeps, which blocks the whole engine for that time, and `until` raises a `RuntimeError`. Called from an input callback, `wait` also just sleeps.
- Everything is checked once per frame, so a delay is accurate to one frame time.
- While a handle is paused (`handle.pause = True`), its world is paused or the session is paused, the clock of its waits and timers stands still, and frame counts only advance on frames the handle actually ran. Time spent paused does not count towards a delay.
- Only one piece of your code runs at a time, so a waiting function never runs at the same moment as the frame loop and needs no locking. An error raised after a `wait` is reported like any other error inside a handle.

`pause` is a property on handles, worlds and the session, as are `pausephysics` and `pauserendering` on worlds and the session. They accept any truthy or falsy value and store a bool.

## Guide

### Creating, changing and removing objects

```python
obj = scene.obj().create('hello', 10, -4, fg='cyan')

obj.transform.x += 1          # components are plain attributes
obj['x'] = 12                 # or read and write settings by name

copy = obj.clone(x=30)        # same settings, with overrides
obj.ondiscard(lambda: print('gone'))
obj.discard()                 # remove it from the scene
```

`obj.kwargs()` returns the settings that were set explicitly, which is what `clone()` uses.

### Text, colors, fonts and images

`session.style()` returns an ANSI-styled string that you can pass to `create()` like any other text. The engine reads the colors back out of it, so styled text keeps its layout.

```python
title = session.style('TTY', font='slant', color='cyan')
scene.obj().create(title, 2, -1)

session.style('warning', color='orange', bold=True)
session.style('tint', color=(255, 80, 120), bgcolor='darkblue')
```

- **Colors** can be a name (`'red'`, `'brightcyan'`, `'darkgreen'`, `'gray'`, ...) or an `(r, g, b)` tuple.
- **FIGlet fonts** are bundled. `session.styler.fonts()` lists them, and `font=` accepts any name from that list.
- **Shapes** and **images** turn into text too, as described below.
- **Per-object appearance** is set on the transform: `fg`, `bg`, `alpha`, `bgalpha`, `rotation`, `flip` and `shadow`.

#### Shapes

Shapes are available through `session.styler.shapes`: `circle`, `ellipse`, `block`, `triangle`, `diamond` and `line`. Two-dimensional calls return text.

- Shapes grow into sprites when you give them more dimensions: pass the sizes as a sequence (`ellipse((6, 5, 4), char='o')`, `block((10, 10, 10), char='#')`, `triangle(4, (10, 10))` for a pyramid) or set `dims=3` on `circle`, `diamond` and `triangle`; `line(4, axis='z')` runs along any axis.
- Extra axes are named `z`, `w`, ... (`axes=`) and spaced by `step`. Sizes of every multi-dimensional shape (`block` sizes, `ellipse` radii, a pyramid's base, a `line` along an extra axis and its thickness) are in world units, so `(10, 10, 10)` is a regular cube and `(5, 5, 5)` a regular sphere (`aspect` and `step` convert them to cells); two-dimensional shapes keep their sizes in cells.
- Every shape takes `uniform=True` to make its strokes equally thick on screen: `thickness` is then counted in world units, so side lines are drawn `1 / aspect` cells wide (two full block symbols by default) like the top and bottom ones.
- `filled=False` draws a wireframe (the edges of a block or pyramid, the great circles of a sphere), `filled=True` fills the whole volume, and `filled=True, surface=True` fills only its surfaces, leaving a hollow shell `thickness` cells thick.

#### Images

Images are converted to text with `session.styler.image(path, width=..., height=...)`. PNG, JPEG, GIF, BMP and PNM are decoded by the engine itself, and other formats (WebP, TIFF, TGA, ...) are decoded through ffmpeg when it is available. If you give neither `width` nor `height`, the image is `80` columns wide (or its own pixel width, if that is smaller), so the result is the same on every terminal. `shades` is the string of characters from darkest to brightest, and defaults to a 256-step gradient from a space to `█`. It is plain monochrome unless you pass `color=True`, and `bgcolor=` (a name or `(r, g, b)`) fills every cell with that background and blends transparent pixels into it.

```python
ring = session.styler.shapes.circle(5)
scene.obj().create(ring, 10, -4)

photo = session.styler.image('logo.png', width=40)
scene.obj().create(photo, 0, -2)
```

### Fades and smooth movement

```python
obj.transform.fade(0, time=1)                          # fade out over one second
obj.transform.fade(0, time=1, discard=True)            # ...and remove it afterwards
obj.transform.fade(1, time=0.5, delay=0.2, ease='linear')

scene.fade((0, 0, 0), time=2)                          # fade the whole scene to black
```

`transform.lerp(weight, **targets)` moves any numeric setting a fraction of the way toward a target, which is handy for smoothing inside `update`:

```python
def update(self):
    self.hero.transform.lerp(0.2, x=self.target_x)
```

### Input

Input lives on `session.inp`. Callbacks receive as many of their possible arguments as their signature accepts, so a callback can take none, some or all of them.

This section covers the [keyboard](#keyboard), [mouse](#mouse), [mouse lock](#mouse-lock), [virtual cursor](#virtual-cursor), [gamepads](#gamepads) and [text input](#text-input).

#### Keyboard

```python
inp = session.inp

inp.onpress('space', jump)                 # on key down
inp.onrelease('space', stop_jump)          # on key up
inp.onkey(None, log_key, event='press')    # every key; cb(key, event)
inp.onpress('x', quit, once=True)          # remove itself after firing
inp.onpress('a', go_left, caps=True)       # matches 'a' and 'A'

inp.held('left')                           # True while the key is down
inp.held(['left', 'a'])                    # True if any of them is down
inp.held()                                 # list of every key currently down

```

Key names include letters, digits, `up`, `down`, `left`, `right`, `space`, `esc`, `enter`, `tab`, `backspace` and `shift`.

Callbacks can be removed again with `offpress`, `offrelease`, `off(handle)` and `offall`.

#### Input backends

**How accurate `held()` and `onrelease()` are depends on the input backend.** The engine uses the first one that works:

1. The `keyboard` package, which reports real presses and releases. It needs root on Linux and macOS, and is skipped over SSH.
2. The kitty keyboard protocol, in terminals that support it, which does the same.
3. Operating-system key tracking built into the engine, which needs no extra package and also reports real presses and releases: evdev on Linux (read access to `/dev/input`, through root or the `input` group), a low-level keyboard hook on Windows, and an event tap on macOS (it needs Input Monitoring permission). It is skipped over SSH.
4. Plain terminal input otherwise. Terminals do not send release events, so a key counts as held while it keeps repeating. Pass `delay=` to `held()` or `onrelease()` to control how long a key stays held after its last repeat.

`inp.backend` reports the one in use: `'keyboard'`, `'kitty'`, `'evdev'`, `'kernel'` (Windows and macOS) or `'terminal'`. To force a backend, pass `backend=` to `Session()` (`'auto'`, `'keyboard'`, `'kitty'`, `'kernel'` or `'evdev'`, or `'terminal'`); a forced backend that is unavailable raises `RuntimeError`.

Ctrl+C stops a running session on every backend. Terminals using the kitty keyboard protocol report it as a key event rather than an interrupt, so the engine converts it into a `SIGINT` itself: it raises `KeyboardInterrupt` as usual, and a handler installed with `signal.signal(signal.SIGINT, ...)` takes over as usual.

Backends with real key events repeat a held key's `onpress` callbacks the way a terminal would: first after `repeatdelay` seconds (default `0.5`), then `repeatrate` times per second (default `30`). Both are `Session()` options, and a `repeatrate` of `0` turns repeating off.

#### Mouse

```python
inp.onmouse('click', on_click)             # cb(x, y, data, event)
inp.onmouse('move', on_move)               # 'click', 'release', 'move', 'wheel' or 'any'
inp.mouse                                  # current mouse position
```

Mouse state is also available directly: `inp.mouse` is the current position, `inp.mouseheld(button)` tells whether a button is down (`0` left, `1` middle, `2` right) and `inp.wheel` is the last wheel step (`1` up, `-1` down, `0` none). `onmouse('move', ...)` fires for motion with or without a button held. `inp.mousedelta()` returns how far the mouse moved since the last call, in cells, for mouse look.

#### Mouse lock

`inp.lockmouse()` holds the pointer so that `mousedelta()` keeps reporting motion past the window's edge, and returns the method in use. `inp.unlockmouse()` releases it and `inp.mouselocked` is the method or `None`. Lock from a click, so that the pointer is over the terminal, and bind a key that unlocks. The lock pauses while the terminal is unfocused (with `watchfocus`) and ends with the session. Deltas are fractional while locked.

| Method | Used on | How it works |
|---|---|---|
| `win32` | Windows | the pointer is warped back to the middle of the window |
| `macos` | macOS | the pointer is warped back to where it was locked |
| `x11` | Linux with X11 | the pointer is warped back to the middle of the window |
| `evdev` | Linux, including Wayland and the console | mice are read and grabbed directly; needs read access to `/dev/input`, usually by joining the `input` group, which also lets any of your programs read every key and mouse. Touchpads are not grabbed and behave as in `terminal` |
| `terminal` | SSH and everything else | nothing is locked; holding the pointer at the window's edge keeps turning |

`lockmouse('terminal')` or another name forces a method and raises `RuntimeError` if it is unavailable.

`inp.setmouse(x, y)` moves the pointer to the cell `(x, y)`, the coordinates `inp.mouse` uses, and returns whether it could. With `win32`, `macos` and `x11` it moves at once; while the mouse is locked, it sets where the pointer is left on unlock. The pointer is moved relative to its last reported cell, so it needs a mouse report first and motion reporting to stay accurate, and it can be off where the terminal does not report its cell size in pixels (always on Windows).

##### Moving the pointer on Wayland

On Wayland it uses a virtual pointer through `/dev/uinput`, also while locked. Wayland does not tell where the terminal window is, so the pointer is moved while `update()` runs and corrected from the cells the terminal reports: `True` means the move has started. The first call takes about a second. If the window is not where it was last found, the pointer sweeps the screen to find it again, which can take a few seconds. It needs write access to `/dev/uinput`:

```sh
sudo modprobe uinput
sudo usermod -aG input "$USER"
echo 'KERNEL=="uinput", GROUP="input", MODE="0660"' | sudo tee /etc/udev/rules.d/99-uinput.rules
sudo udevadm control --reload-rules && sudo udevadm trigger
```

The `input` group also allows the `evdev` lock method. Log out and in after joining it. It does not work over SSH.

#### Virtual cursor

`inp.enablecursor()` draws a cursor above every layer, for consoles without a pointer of their own, and returns it; `inp.disablecursor()` removes it. Clicks, motion and wheel steps arrive through `inp.onmouse`, `inp.mouse` and `inp.mouseheld` as usual. After the arrow keys or your code move the cursor, clicks land where it is until the real pointer moves.

```python
cur = session.inp.enablecursor(shape='cross', color=(0, 255, 255), effects=('pulse',),
                               size=1, sensitivity=1.5, keys={'rightclick': 'enter'})
cur.position = (10, 5)
cur.visible = True
```

- `shape` is `'block'`, `'arrow'`, `'cross'`, `'pointer'` or your own characters, with `\n` between rows; `anchor` is the cell of the shape that points.
- `shape` also takes coloured text, a sprite from `styler.sprite` and what `styler.model` or `styler.image` return, loaders included. Cells with their own colours keep them, so `color`, `pulse` and `rainbow` only affect the rest, and a sprite with layers shows its front view.
- `color`, `background`, `size`, `rate` and `effects` (`'pulse'`, `'blink'`, `'flicker'`, `'rainbow'`) set the look.
- Arrow keys move it and space clicks. `keys=False` turns this off, `keys={...}`, `bind()` and `unbind()` change it, and `keyspeed`, `keyaccel` and `keydelay` set how a held key moves. Bound keys still reach your own handlers.
- `inp.lockmouse()` also locks the cursor: it stays where it is, the mouse and the arrow keys no longer move it, `mousedelta()` keeps reporting mouse motion, and `inp.mouse` and clicks give the cursor's cell. `cur.locked` tells whether it is held, `hidelocked=True` hides it meanwhile, and `position` can still be set from code. `inp.unlockmouse()` releases it.
- `source` is `'auto'`, `'terminal'`, `'gpm'`, `'evdev'` or `'keys'`. On a Linux console `'auto'` tries GPM (`/dev/gpmctl`), then evdev (needs read access to `/dev/input`); elsewhere it uses the terminal's mouse reports.

`inp.ttyactive` is true when the program runs on a Linux virtual console that is currently on screen.

#### Gamepads

`inp.gamepad(0)` returns the first controller, plugged in or not yet, and `inp.gamepads` lists the connected ones. Controllers are read on Linux (evdev) and Windows (XInput, without the guide button), not on macOS or over SSH, and are updated together with the rest of the input.

```python
pad = session.inp.gamepad()
pad.onpress('a', lambda: pad.rumble(strong=1.0, weak=0.4, duration=0.2))
pad.onrelease(None, lambda button: print(button))

x, y = pad.left
if pad.held('lb') or pad.rt > 0.2:
    ship.physics.xvel += x
```

Buttons are `a b x y lb rb lt rt back start guide ls rs up down left right`, named by their position on an Xbox controller. `pad.left` and `pad.right` are `(x, y)` from -1 to 1 with up positive, `pad.lt` and `pad.rt` go from 0 to 1, and `pad.deadzone` (0.15) and `pad.threshold` (0.5, where a trigger counts as held) can be changed. `pad.rumble` returns whether it started, `pad.stoprumble()` ends it early, and `pad.connected` and `pad.name` tell what is plugged in. While the terminal is not focused, buttons are released, sticks read zero and rumble stops.

#### Text input

```python
def start(self, scene, session):
    scene.obj().create(x=1, y=-1, fixed=True, textinput={'prompt': '$ ', 'inp': session.inp, 'submit': self.run})
```

The `textinput` component draws the prompt, the text and a cursor as the object's text. A single line edits like a shell: arrows, `Home`, `End`, word movement with `Ctrl` or `Alt`, `Ctrl+A/E/B/F/W/U/K/Y/T/D`, `Alt+D/U/L/C/.`, undo with `Ctrl+_`, history with up and down, reverse search with `Ctrl+R`, `Tab` completion, `Insert` to overwrite, paste, and clicking to place the cursor. `Ctrl+C` still interrupts the program.

```python
scene.obj().create(x=1, y=-1, fixed=True, textinput={'inp': session.inp, 'multiline': True, 'width': 60, 'height': 12,
                                                     'numbers': True, 'submit': self.save})
```

With `multiline` it works like a text editor:

- `Enter` adds a line and keeps the indentation. `Alt+Enter` sends the whole text to `submit` and keeps it (`Ctrl+Enter` and `Ctrl+S` too, where the terminal reports them).
- Up, down, `Page Up` and `Page Down` move by lines and keep the column. `Home` goes to the first non-blank, then to the margin. `Ctrl+Home` and `Ctrl+End` go to the ends of the text.
- `Shift` with a movement key, or dragging the mouse, selects. `Ctrl+A` selects all, `Ctrl+X` cuts, `Alt+W` or `Ctrl+Insert` copies, `Ctrl+V` or `Shift+Insert` pastes. Copied text is also offered to the system clipboard, which some terminals ignore.
- `Tab` and `Shift+Tab` indent and unindent. `Ctrl+Z` undoes and `Ctrl+Y` redoes.
- `height` rows are shown and follow the cursor, and the mouse wheel scrolls them. `width` wraps long lines, or scrolls sideways with `wrap=False`. `numbers` adds line numbers.

`entersubmits=True` turns a multiline input into a chat box instead: `Enter` sends and clears, `Alt+Enter` adds a line.

The cursor highlights the character under it in `cursorcolor`. `cursorchar` draws a symbol such as `'_'`, `'|'` or `'▌'` in that cell instead.

Settings are `value`, `prompt`, `width`, `height`, `wrap`, `numbers`, `tabsize`, `mask` (for passwords), `multiline`, `entersubmits`, `active`, `inp`, `completer(value, cursor)`, `history`, `cursorchar`, `cursorcolor`, `selectioncolor`, `capture`, and the callbacks `submit(value)`, `cancel()` for `Esc` and `eof()` for `Ctrl+D` on an empty input. `obj.textinput.insert(text)` and `clear()` change the text, and `selection` reads it.

While an active input has `capture` on, `onpress` and `onkey` presses do not fire and `held()` is false, so typing does not trigger controls. `inp.ontext(callback)` gives the same typed text to your own code as `callback(kind, value, ctrl, alt, shift)`, where `kind` is `'text'`, `'key'` or `'paste'`.

### Physics

Giving an object any physics setting makes it a physics body. By default bodies are `dynamic` (they move) and `solid` (they block other solids).

```python
scene.physics.gravity = (0, -1)                     # (x, y) acceleration for the whole scene

ball  = scene.obj().create('O', 10, 0, bounciness=0.8)
floor = scene.obj().create('#' * 40, 0, -10, dynamic=False)   # immovable
```

| Setting | Meaning |
|---|---|
| `xvel`, `yvel`, `avel` | Linear velocity in cells per tick, and angular velocity. |
| `dynamic` | `False` makes the object immovable, so it acts as a wall or floor. |
| `solid` | Whether other solid bodies are blocked by it. |
| `phantom` | Lets other bodies pass through, while still reporting overlaps. |
| `bounciness`, `friction` | Surface behavior on contact. |
| `mass` | Defaults to the number of visible characters. |
| `precision` | The largest distance, in cells, a body moves per sub-step while checking for collisions. Defaults to `scene.physics.precision` (`0.5`). Free space is crossed in one jump, so it only costs time near obstacles. |
| `rprecision` | How coarsely a rotating body is tested for collisions, in degrees per piece. Automatic by default: a piece moves the outermost cell by at most `precision` cells, and never less than `3` degrees. Assign a number (for example `rprecision=3`) to pin it, or `None` to return to automatic. |
| `gravity` | An `(x, y)` pair that overrides the scene's gravity for this object. |
| `drag` | Overrides the scene's drag for this object. |
| `bouncethreshold` | Impact speed below which a collision does not bounce. Defaults to `scene.physics.bouncethreshold` (`0.25`); set it to `0` to let shallow impacts bounce. When two bodies disagree, the lower value wins. |

#### Rotation steps

Every rotation step re-rasterizes the shape, which is most of the cost of a scene full of spinning bodies. `scene.physics.rotationstep` (degrees, default `0` = off) makes spinning bodies accumulate their rotation and commit it in multiples of that angle. Frames that would turn less than one step skip the rotation work, and the rotation cache hits more often. The rotation never drifts: it stays within one quantum of the exact value.

```python
scene.physics.rotationstep = 3   # spin in 3-degree steps; 0 restores exact rotation
```

Pick a value of a few degrees or less, since the terminal grid cannot show finer turns anyway. It only affects bodies that spin through `avel`, and results stay identical with and without the native core.

#### Reacting to contact

```python
# Blocked by a solid: check the contact flags after the tick.
ball.physics.touch          # (touching_horizontally, touching_vertically)

# Overlapping something: ontouch fires while the objects overlap, which makes
# a phantom object a good trigger zone.
zone = scene.obj().create('[    ]', 20, -5, dynamic=False, phantom=True)

def entered(other):
    print('something is inside the zone')

player.physics.ontouch(entered)
```

`ontouch(callback, when=None, once=False)` accepts a `when(other)` filter and can be limited to a single call with `once=True`.

`ontouch` fires when one body moves into another. A body that is only resting against, or pushed against by, another body does not trigger it, so use `touch`, `sides` and `grounded` for that case.

#### Pure and stateless callbacks

These markers keep the [native core](#native-core) fast when callbacks are involved.

After a touch callback or a callable ghost runs, the native physics core assumes the callback may have changed any body and refreshes its mirror of the scene before the next body steps. A callback that only reads the scene (plays a sound, counts, logs, returns a verdict) can be marked with `ttyengine.pure` so that refresh is skipped:

```python
import ttyengine

@ttyengine.pure
def entered(other):
    sound.beep(660)

player.physics.ontouch(entered)
player.physics.ghost(ttyengine.pure(lambda other: other is ally))
```

A pure callback must not write to any object, component or scene setting, and must not add or discard objects. `ontouch(..., once=True)` callbacks and callbacks whose `when` filter is not also marked pure are never treated as pure.

A callable ghost normally makes the native core hand the whole body step to Python. A ghost function that takes one parameter (the other object) and whose answer does not depend on any body's position, rotation, velocity or other physics state (for example it compares teams or reads a flag you set yourself) can be marked with `ttyengine.stateless`. The native core then asks it for a verdict during the step, in the same order and with the same results as the Python path, and the step stays native:

```python
@ttyengine.stateless
def same_team(other):
    return getattr(other, "team", None) == me.team

me.physics.ghost(same_team)
```

A stateless function counts as pure, must not write to anything, and must give the same answer for the same pair of objects for the whole step. Functions that take the overlapping cells as a second parameter are never asked natively. A pair that includes a body the core cannot step (a jointed one, say) is still handled in Python unless the verdict is that they pass through each other.

#### Passing through each other

`ghost(other)` stops two bodies from colliding, and `unghost(other)` makes them collide again. `other` is an object, or a function that is called with the other object (and, if it takes a second parameter, the overlapping cells) and returns `True` while the pair should pass through each other. Ghosting works in both directions, so `unghost` clears it whichever of the two bodies it was set on, and it returns `True` when something was removed. Pairs that a joint keeps apart stay ghosted, and a function is removed by passing the same function again.

```python
bullet.physics.ghost(shooter)       # the bullet passes through the shooter
...
bullet.physics.unghost(shooter)     # now it collides with the shooter again
```

#### Headings and bouncing

`transform.forward` and `transform.bounce` use the object's `rotation` as the heading unless you pass `angle=`. Assigning the result to `rotation` also turns the sprite and its collision cells, so keep a separate heading and pass it as `angle` when the object should not rotate:

```python
heading = ball_heading                                  # your own variable, in degrees
if ball.transform.approaching(normal, angle=heading):  # True when moving into the surface
    heading = ball.transform.bounce(normal, angle=heading)
heading = ball.transform.bounce(normal, angle=heading, incoming_only=True)   # same check in one call
dx, dy = ball.transform.forward(1, angle=heading)
```

### Humanoid figures

A `humanoid` component turns an object into the root of a jointed, posable figure. A figure is a graph of parts: every part is built from the text you give it, one part has no parent and becomes the object itself, and every other part hangs off a parent through a joint. Nothing is built in, so the same component makes people, spiders, robots or trees.

```python
parts = {
    'torso': '###\n###\n###',
    'head': {'text': 'O', 'parent': 'torso', 'at': 'top', 'joint': 'neck'},
    'left_arm': {'text': '|\n|\n|', 'parent': 'torso', 'at': 'top_left', 'pin': 'top', 'shift': (-0.5, 0),
                 'joint': 'shoulder', 'group': 'arm'},
    'right_arm': {'mirror': 'left_arm'},
    'left_thigh': {'text': '|\n|\n|', 'parent': 'torso', 'at': 'bottom_left', 'pin': 'top', 'shift': (0.5, 0),
                   'joint': 'hip', 'group': 'thigh', 'density': 10},
    'right_thigh': {'mirror': 'left_thigh', 'flip': False},
    'left_shin': {'text': '|\n|\n|', 'parent': 'left_thigh', 'joint': 'knee', 'group': 'shin',
                  'density': 10},
    'right_shin': {'mirror': 'left_shin', 'flip': False},
}
poses = {'arms_out': {'arm': 90}, 'crouch': {'thigh': -60, 'shin': 100}}
cycles = {'walk': {'left_thigh': {'amp': -32}, 'right_thigh': {'amp': 32}, 'arm': {'amp': 35}}}
body = scene.obj().create(None, 20, -10, humanoid={'parts': parts, 'poses': poses, 'cycles': cycles})
figure = body.humanoid

figure.applypose('arms_out')            # poses and cycles are plain dicts: figure.poses, figure.cycles
figure.pose('arms_out')                  # a registered pose name works too
figure.pose({'left_thigh': -30})         # angles are degrees from the rest pose, clamped to joint limits
figure.velocity = (0.2, None)            # moves every part together
figure.animate('walk', phase)            # call each frame with a growing phase
figure.jump(0.6)                         # only while grounded
figure.detach('left_shin')               # frees a part and everything attached to it
figure.ragdoll()                         # releases every joint; figure.ragdoll(False) stiffens them again
```

#### Placement

A part is placed by two anchors that meet at its joint: `at` is a point on the parent and `pin` is a point on the part itself. An anchor is a name (`top`, `bottom`, `left`, `right`, `center`, `top_left`, `top_right`, `bottom_left`, `bottom_right`) or an `(x, y)` pair of fractions of the part's size. `at` defaults to `bottom` and `pin` defaults to the opposite point, so a part sits against the parent on the side of its anchor. `shift=(dx, dy)` moves the joint in cells. The part is snapped to whole cells and the joint sits exactly on its `pin`.

#### Mirroring

`{'mirror': 'name'}` reflects another part across the vertical centre line of the root (or of the part named by the `axis` setting), inherits its text, `density`, `solid`, `z`, `physics`, `style`, `group` and joint, and hangs from the mirror of the source's parent unless `parent` is given. A mirrored joint has its limits and rest angle reversed, and so do the angles you pass through a group name; set `flip` to `False` to keep the same direction on both sides.

#### Naming

A pose, cycle, `style`, `get`, `settext` or `removepart` key is a part name or a `group`. Every part belongs to a group with its own name and to any `group` names it lists (a string or a list), and mirrored parts share the groups of their source. An exact part name sets the raw angle; a group name applies it with the sign flip of each member.

#### Joints

`joint` is a preset name from `joint.presets` or a dict of joint settings (`range`, `rest`, `elasticity`, `durability`, ...). The default is `hinge`. The `joints` setting overrides joints by group or part name.

#### Ragdoll

`figure.ragdoll(on=True, solid=None, limits=True)` turns every pose-driven joint into a free hinge that keeps its length, so the figure collapses under gravity and swings with impacts. `solid=True` forces every part to collide with the world while it is limp, while the default `None` keeps each part's own `solid` setting, and `limits=True` keeps the joint ranges. While limp, `pose` and `animate` do nothing; `ragdoll(False)` stiffens the joints in their current angles, after which `pose` works again. `figure.ragdolled` tells the current state.

#### Elasticity

The `elasticity` setting is optional and means what it means for every `joint`: unset, each joint keeps the joint default of `1`; set, it is the default for all joints of the figure, and a `joint` dict or the `joints` setting can still override it per part or group. Standing and limp figures use the same value. Values slightly above `1` soften the correction and can remove the sub-cell wobble a heavy standing figure may keep at exactly `1`, and values above about `3` make the figure sag.

#### Limp figures

A ragdoll's limbs are real rigid bodies: each limb is a ball joint pinned at its attach point with its own mass, moment of inertia and angular velocity, and the joint limits are angular impulses between the two bodies, so spin and momentum are conserved and only contacts and friction remove energy. `elasticity` sets how firmly the pins pull back together, as it does for every other joint of the figure.

#### Cycles

A cycle channel is `bias + amp * sin(phase + shift)`, or a bare number for `amp`; `rectify=True` clamps the sine to positive values. `figure.sample(cycle, phase, scale=1.0)` returns the angles and `figure.animate(cycle, phase, weight=1.0, scale=1.0)` applies them.

#### Other part settings

`text`, `parent`, `at`, `pin`, `shift`, `joint`, `mirror`, `flip`, `group`, `density` (mass per non-blank cell), `solid`, `z`, `physics`, `style` and `spaces`. `spaces` (default `False`, also a humanoid setting) makes a part's size ignore a trailing newline like the renderer does; with `spaces=True` the empty last line counts as a row, so `'█\n' * 3` is four rows tall and whatever hangs from it sits one row lower. A part's `solid` is unset by default and then follows the figure's `solid`, whose default `None` makes every part collide with the world; `solid=False` on a part keeps it from ever colliding and `solid=True` makes it always collide. The figure's `solid` can also be a bool or a list of part or group names. The parts of one figure never collide with each other. `addpart(name, spec)` and `addparts({...})` grow a figure later.

### Lighting

The `light` component turns an object into a light source, and `scene.ambient` sets the base brightness (`1.0` by default, so lower it to make lights stand out).

```python
scene.ambient = 0.2
scene.obj().create('*', 20, -6, light={'color': 'yellow', 'radius': 12})
```

| Setting | Default | Meaning |
|---|---|---|
| `color` | white | Color of the light. |
| `alpha` | `1.0` | Strength. |
| `radius` | `15` | Reach of the light. |
| `falloff` | `1.0` | How the light weakens with distance. |
| `shadows`, `shadowalpha`, `selfshadow` | `True`, `1.0`, `False` | Whether solid objects cast shadows, how dark they are and whether an object shades itself. |
| `translucent` | `True` | Let transparent cells cast lighter shadows. |
| `cone`, `direction` | `None`, `0` | Beam angle in degrees and where it points. |
| `focus`, `length` | `0`, `0` | How much the light favors the way it faces (0 to 1), and the length of an elongated source. |
| `offset` | `(0, 0)` | Position of the source relative to the object. |
| `mix` | `0.35` | How strongly the light color tints what it lights. |
| `glow` | `False` | Draw a halo around the light. |
| `affect` | `None` | Which objects are lit, see [Choosing objects](#choosing-objects). |
| `faces` | `0` | Shade surfaces by the direction they face, from 0 to 1. |
| `on` | `True` | Switch the light off without removing it. |

With `faces`, surfaces are shaded by the direction they face. At `1` a cell facing the light gets the full light and a cell facing away gets none. The direction comes from the shape of the sprite, so lines, text and flat objects are lit as before.

### Sound

Audio goes through `session.sound`, which every handle can also receive as the `sound` parameter. Files are decoded and cached on first use, and the engine can synthesize simple sounds without any audio files.

```python
sound.beep()                                       # short blip
sound.play(sound.tone(440, 0.5, wave='sine'))      # a sustained note
sound.play(sound.melody('C4 E4 G4:2', beat=0.25))  # note names, optional :beats

voice = sound.play('music.wav', loop=True, volume=0.6)
voice.pitch = 3                 # semitones
voice.pan = -0.5                # left
voice.stop(fade=1.0)
```

`play()` returns a `Voice`, which you can pause, resume, seek, fade and give an `oncomplete` callback. WAV files load without extra tools, and compressed formats need [ffmpeg](#optional-extras). Sounds load in the [background](#background-loading). Pass `Session(sound=False)` to turn audio off entirely.

### Camera

This covers the flat view. For rotation in depth and perspective, see [3D camera](#3d-camera).

```python
scene.camera.transform.x = 40                       # move the view
scene.camera.follow(hero)                    # center the view on an object
scene.camera.follow(hero, smooth=8)          # ease toward it instead of snapping
scene.camera.follow(hero, offset=(0, 3))     # keep the target slightly off-center
```

Call `follow()` from `final` so the camera sees the object's position after physics. `scene.camera.transform.rotation` rotates the view. The [fade](#fades-and-smooth-movement) and [region](#regions) sections cover related effects.

### Worlds and sessions

Each world has its own scene and handles, and the session composites its worlds into one frame. This is useful for a HUD layered over a game, or a menu with its own camera.

Give a world its own `region` to confine it to one part of the screen, for example a status bar or a sidebar (see [Regions](#regions)).

```python
from ttyengine import Session

session = Session()
game = session.World()
hud  = session.World()

game.launch(game_handle)
hud.launch(hud_handle)

session.run()
```

The `Simulation` returned by `start()` exposes `sessions`, `worlds`, `handles` and `scenes`, and handles can reach it through their `simulation` parameter.

### Regions

The engine does not have to own the whole terminal. A session draws inside a **region** of the screen, and every world can draw inside a **region** of that. This is how you use TTY Engine for a status line, a progress bar, a sidebar or a full text UI, not only for games.

| Level | Setting | Meaning |
|---|---|---|
| Session | `Session(region=...)` or `session.region` | The part of the terminal the engine draws in. Anything outside it is left untouched. |
| World | `session.World(region=...)` or `world.region` | The part of the session's region this world draws in. `None` means all of it. |
| Scene | `scene.canvas`, `scene.view` | What the world ended up with: the size of the area it may draw in, and the visible window inside it. |

A region can be written in any of these forms:

```python
from ttyengine import region

region.line(-1)                          # one row: the last line of the terminal
region.column(0)                         # one column: the first one
region.top(3)  region.bottom(2)          # bars across the full width
region.left(20)  region.right(20)        # panels across the full height
region.box(5, 2, 40, 10)                 # x, y, width, height
region.centered(60, 20)                  # a fixed size in the middle
region.inline(4)                         # 4 rows below the cursor (see below)

(5, 2, 40, 10)                           # a plain tuple: x, y, width, height
{"top": 1, "bottom": 1}                  # insets: everything but the first and last row
{"left": 2, "right": 2, "top": 1}        # keys: x/left, y/top, width, height, right, bottom
(0, 0, "50%", "100%")                    # percentages of the available space
("end", "end", 20, 3)                    # "start", "center" or "end" for x and y
None                                     # everything
```

#### Region values

| Value | x, y | width, height |
|---|---|---|
| A number | Cells from the top left | Size in cells |
| A negative number | Cells from the far edge (`-1` is the last row or column) | Leave that many cells unused at the far end |
| `None` | `0` | The rest of the available space |
| `"40%"` | That share of the available space | That share of the available space |
| `"start"`, `"center"`, `"end"` | Align inside the available space | n/a |

Regions are always clamped to the space they are resolved in, so they never fail on a small terminal. Invalid values raise `ValueError`. `region.resolve(spec, width, height)` returns the resulting `Region(x, y, width, height)` for any spec, and the session's `area` shows what it currently covers.

```python
from ttyengine import Session, region

session = Session(region=region.line(-1), clearonstop=False)   # a status line
```

#### Views and canvases

Several worlds can share one session, each with its own region:

```python
session = Session()
header  = session.World(region=region.top(1))
sidebar = session.World(region={"top": 1, "bottom": 1, "width": 24})
body    = session.World(region={"top": 1, "bottom": 1, "left": 24})
footer  = session.World(region=region.bottom(1))
```

Each scene sees only its own area: `scene.view` is `(x, y, width, height)` of the visible window and `scene.canvas` is the size of the space it sits in. The camera, `follow()` and `focus()` use the view's size, and everything outside the view is clipped. You can also set it by hand with any region (set `autodim=False` on the world so it is not reset every frame):

```python
scene.view = region.bottom(2)
scene.view = {"left": 1, "right": 1}
```

`y` in `scene.view` counts down from the top. Both `scene.view` and `scene.canvas` report changes through `onchange`.

#### Inline output

`region.inline(rows)` reserves rows at the current cursor position instead of at a fixed place on the screen, for spinners, progress bars and live tables inside an ordinary command-line program. The engine scrolls the terminal if there is not enough room below the cursor, keeps the normal screen (no alternate screen) and leaves the scrollback alone. When the session stops, the rows are cleared and the cursor goes back to where the region started, or with `clearonstop=False` the last frame stays and the cursor moves below it.

```python
from ttyengine import start, region

start(progress, region=region.inline(2), clearonstop=False)
```

Other regions smaller than the whole terminal do not use the alternate screen either, and the cursor returns to where it was when the session stops.

### Networking

`ttyengine.net` shares a running simulation between processes over TCP, UDP or both, using only the standard library. A `Node` is one participant: it can listen (`host`), connect (`connect`) or do both, so the same code builds a dedicated server, a client, or a peer-to-peer mesh. A `Sync` shares engine state over a node.

```python
from ttyengine import Session, net

node = net.Node('alice')
node.host(7777)                                  # listen on tcp and udp port 7777

other = net.Node('bob')
other.connect(('127.0.0.1', 7777), 'udp')        # or 'tcp', or 'auto'
```

- **Topology.** By default a node that hosts relays messages between the nodes connected to it (a star). `Node(mesh=True)` makes every node that joins also connect to the nodes already there, so each pair talks directly and nothing is relayed. `Node(password=...)` rejects nodes with a different password; the check is an HMAC over a per-connection nonce, so the password is never sent and a captured handshake cannot be replayed. A relayed message is only accepted from the node it claims to come from, or from the host this node joined, and `Sync` honours forwarded entities only from that host.
- **Transports.** TCP links use length-prefixed frames. UDP links add a handshake, reliable ordered delivery with retransmission and fragmentation for large messages, a latest-wins unreliable mode, keep-alives and round-trip timing. Everything is non-blocking and driven by `node.update()`, which `Sync.attach` calls every frame.
- **Messages.** `node.send(channel, data, to=None, reliable=True)` and `node.on(channel, callback)` carry any mix of `None`, `bool`, `int`, `float`, `str`, `bytes`, `list`, `tuple`, `dict` and `set`. `'@join'` and `'@leave'` report peers coming and going.

#### Sharing state

Every layer of the simulation is shared the same way, from the session down to a single variable:

```python
from ttyengine.net import Node, Sync

sync = Sync(node)
session = Session()
sync.share(session, 'game')          # session -> worlds -> scenes -> objects -> components -> variables
sync.attach(session)                 # pump the network inside the frame loop
```

| Share | What travels |
| --- | --- |
| `session` | `bgcolor`, `fgcolor`, `pause`, `pausephysics`, `pauserendering` and its worlds |
| `world` | `layer`, `pause`, `pausephysics`, `pauserendering` and its scene |
| `scene` | `physics.gravity`, `physics.drag`, `physics.precision`, `physics.bouncethreshold`, `aspect`, `ambient` and its objects |
| `obj` | every setting of every component it has (`transform`, `physics`, `joint`, `light`, `force`, `pen`), plus plain attributes you name |
| `(obj, 'x', 'y')` | just those variables |

- **Roots have names.** `share(target, 'name')` must be called with the same name on every node that takes part. The cameras, terminal settings and other per-screen values are not shared unless you ask for them with `vars=`.
- **Choosing variables.** `vars=('transform.x', 'hp')` shares exactly those variables of the object (`'transform'` means the whole component, a bare name such as `'x'` is looked up like `obj['x']`, and names that are not settings are read as plain attributes). `vars={'obj': (...), 'scene': (...)}` applies to every layer of that kind below the root and `exclude=` removes variables the same way. `ignore(obj)` and `filter=` keep objects out of the shared scene.
- **Ownership.** Each entity has one owner and only the owner's changes are accepted. Roots belong to the host (`owner=net.LOCAL` or a peer id changes that), objects belong to the node that created them. `sync.transfer(obj, peer)` hands an object over, and `sync.transfer(obj, peer, vars=('physics.xvel',))` hands over single variables, so a client can steer an object the host simulates.
- **Replicas.** An object owned by another node is frozen: the local physics and joints skip it and the owner's values are applied instead. `Sync(replicas='live')` keeps simulating it between updates. When an owner leaves, `orphans='drop'` removes its objects, `'adopt'` gives them to the lowest remaining node id and `'keep'` leaves them in place.
- **Reliability.** `share(..., reliable=False)` sends variable changes as latest-wins datagrams and refreshes the full state every `Sync(resync=1.0)` seconds so lost packets heal. Creating and removing entities is always reliable. `Sync(rate=30)` limits how often changes are sent.
- **Unshareable values.** Values that cannot travel, such as the functions used for `light.affect` or `force.affect`, are skipped and listed in `sync.skipped`. Naming one in `vars=` raises `NetError`. Custom components join in with `net.register(MyComponent)`.

## 3D and extra dimensions

### Extra axes and sprites

By default a scene has three axes, `('x', 'y', 'z')`, where `z` is only the draw order. `scene.axes` takes a count or a tuple of names (`('x', 'y', 'z', 'w', 'a4')`) and gives every object more positions. The extra axes never change what is drawn or what collides, unless you ask for that below.

```python
scene.axes = ('x', 'y', 'z', 'w')
ship = scene.obj().create('^', 5, -3, w=4)     # create() takes the extra axes by name
ship.transform.w += 1
ship.transform.pos                              # (x, y, z, w)
ship.physics.wvel = 2                           # velocity along an extra axis (zvel, wvel, ...)
scene.camera.transform.pos                                       # the camera as a vector over the same axes
```

A gravity tuple may have one value per extra axis. An object with a sprite occupies a layer of cells on every extra axis, not just one. Build one from strings with `session.styler.sprite(layers, axes=None, step=1, spaces=False)`: a list of strings stacks along `z`, a list of lists along `z` and `w`, and so on. `axes` and `step` choose the axes and their spacing.

```python
cube = session.styler.sprite(['###\n###', '@@@\n@@@', '%%%\n%%%'])
scene.obj().create('', 10, -4, sprite=cube)
scene.obj().create('HUD', 0, 0, projected=False)   # stays flat whatever the camera does
```

Without a projecting camera (see below) a sprite shows its flattened footprint, so sprites are safe in scenes that never rotate the camera.

#### Building sprites

```python
big = session.styler.scale(cube, 2, 1)            # factors for x and y; the extra axes follow x
big = session.styler.scale(cube, 2, 1, 3)         # or give every extra axis its own factor
big = session.styler.scale(cube, 2, 1, z=3)       # or by axis name
text = session.styler.scale('ab\ncd', 2, 1)       # plain styled text scales too

merged = obj.transform.merge('ab\ncd', (cube, 1, 1, 1), dz=2)
```

- `scale` repeats cells to enlarge and keeps the visible cell of each block to shrink, with styles intact.
- `transform.merge` takes layers that are text, sprites or `(layer, ox, oy, oz, ...)` tuples, shifts every layer along the extra axes with `dz=`, `dw=` like `dx` and `dy`, and centres layers on every axis they share (`center=False` keeps their origins). The result is one sprite over the union of the axes, and text merged with text still returns text. This lets a texture from `session.styler.image` be rotated with `Styler.rotate` and merged into a single sprite.

### 3D camera

`scene.camera.transform.xrotation`, `yrotation` and `zrotation` (same as `rotation`) rotate the view about each axis, `scene.camera.transform.turn('x', 'w', degrees)` rotates in any plane of the axes, and `scene.camera.lens.perspective` is the eye distance in front of the camera (`0` keeps the view orthographic). Once any rotation other than the camera's `zrotation`, or a perspective, is set, every object is placed in the scene's axes, rotated, projected and drawn through a depth buffer. Otherwise rendering is unchanged. Objects rotate the same way through `xrotation`, `yrotation`, `zrotation` and `turn('x', 'w', degrees)`.

```python
scene.camera.transform.yrotation = 30
scene.camera.lens.perspective = 60       # eye distance, in cells
scene.camera.lens.near = 4           # with perspective on, do not draw cells closer to the eye than this
scene.camera.lens.far = 120   # do not draw objects farther from the camera point
scene.fog.distance = 100              # colour and background blend toward fog.color between fog.start and fog.distance
scene.fog.start = 40
scene.fog.color = (10, 10, 40)    # default: the scene background
```

#### Rotating about own axes

Setting an angle rotates about the scene's axes. `rotateby` and `turnby` add to the rotation about the camera's or object's own axes instead, so that a drag pitches and yaws it whichever way it already faces:

```python
scene.camera.transform.rotateby(y=dx, x=dy)               # yaw and pitch about the camera's own axes
scene.camera.transform.rotateby(z=roll)                   # roll
scene.camera.transform.rotateby(x=10, local=False)        # about the fixed scene x axis instead
scene.camera.transform.turnby('x', 'w', 5)                # any plane of the scene's axes

ship.transform.rotateby(x=2)                # objects take the same calls, about their own axes
ship.transform.turnby('x', 'w', 5, local=False)
```

Positive angles have the sense of the matching property (`xrotation += 10` and `rotateby(x=10)` turn the same way). The result is stored back in the normal angle properties, so `xrotation`, `turns` and the other angle properties can still be read and set afterwards, and a roll-only call never switches the scene to projected rendering.

#### Orbiting and moving

```python
scene.camera.orbit(ship, yaw=5, pitch=2)        # turn around a focus and keep it in the middle
scene.camera.orbit((10, 0, 4), yaw=5, recenter=False)   # turn around a point that stays where it is on screen
scene.camera.orbit(ship, distance=40)           # set the eye distance while orbiting
scene.camera.lookfrom((0, 20, 60), ship)        # put the eye at a point, looking at a target
scene.camera.aim(yaw=30, pitch=20)              # set absolute angles, with no roll unless given
scene.camera.first_person(eye, yaw=90, pitch=0)  # look out from a point; positive yaw turns right
scene.camera.move(right=1, up=0, forward=2)     # move along the view's own axes, in world units (1 = one row or two columns)
scene.camera.focal = ship                       # move the focus without turning
right, up, forward = scene.camera.basis()
scene.camera.eye                                # eye position, or None without perspective
scene.camera.lens.fov = 60                      # vertical field of view, another way to set perspective
scene.camera.lens.zoom = 2                      # magnification
```

`orbit()` turns yaw about the scene's `y` axis and pitch about the camera's own `x` axis. A target is an object or a point. To zoom in perspective without moving the eye, use `lens.zoom`; changing `lens.perspective` or `lens.fov` moves the eye.

#### How projected scenes are drawn

A sprite whose layers are at most one unit apart is a solid: only the faces next to an empty cell are drawn, faces turned away from the eye are skipped, and each screen cell takes the nearest face under its centre. Layers farther apart and plain text are flat sheets. Objects outside the view are skipped before any of this work, and geometry is cut at `lens.near`. The same step runs in the native core when it is available.

`lens.near` hides the parts of an object that are inside or right in front of the eye, which would otherwise be magnified so much that they smear over the screen. Distance for `lens.far` and fog is measured from the camera point in every axis. These settings are per scene; share them with `sharevar` if other clients need them.

### Raycasting and picking

```python
hit = scene.raycast((0, 0, 40), (0, 0, -1))                 # origin and direction
hit = scene.raycast(gun.transform.pos, to=enemy.transform.pos, ignore=[gun])
hits = scene.raycast(origin, direction, distance=50, every=True)   # every object on the way, nearest first
hit = scene.pick(column, row)                               # what is under a screen cell, such as the mouse
near = scene.overlap((10, 0, 0), 5, where=lambda o: o is not hero)   # objects within a radius

if hit:
    hit.obj, hit.point, hit.distance, hit.normal, hit.cell, hit.coord

scene.camera.ray(column, row)               # (origin, direction) of the ray through a screen cell
scene.camera.world(column, row, depth=0)    # the point under a screen cell on the plane z=depth
scene.camera.screen((x, y, z))              # (column, row, scale), or None behind the eye
```

Points are in world units (`x` and `y` in cells), with one value per axis; missing values are taken from the camera. Directions are in the same units, and `distance` is measured with `x` scaled by `aspect`. `hit.cell` is the world cell that was hit and `hit.coord` the cell of the object's text or sprite. Rays test the drawn cells of every shown object, treat `z` as a real depth even in a flat scene, and skip `projected=False` objects.

#### Choosing objects

`where=` in `raycast`, `pick`, `overlap`, `pathfind` and `camera.avoid` takes the same rules as `affect` on lights and forces: an object, a list of objects or rules, a function, or `'physical'`, `'solid'`, `'phantom'`, `'dynamic'`, `'static'` (prefix `!` to negate). The named conditions read the `physics` component.

```python
scene.overlap(pos, 0.5, where=walls)
scene.raycast(eye, aim, where=[walls, enemies])
scene.pathfind(start, goal, where='solid')
```

### Placing objects in 3D

- `obj.transform.volume.place(point)` puts the centre of an object at a point, whether it is text, a billboard or a sprite. `align` picks another part of its box per axis, from `-1` to `1`: `place(point, align=(0, -1))` stands it on the point.
- **Billboards:** `scene.obj().create('(o)', 0, 0, billboard=True)` keeps an object facing the camera, for items, labels and characters in a 3D scene.
- **Head-up display:** `scene.obj().create('HP 100', 0, 0, fixed=True, spaces=True)` stays at that place in the view while the camera moves and turns. It is drawn over the 3D scene, is not lit, and rays and `overlap` ignore it.

#### Drawing and cutting in depth

```python
pen = cursor.add('pen', penchar='#')
stroke = pen.down((0, 0, 0))        # a point with three or more values draws a sprite
pen.move((4, -2, 6))
pen.up()

pen.cut((2, -2, 0), r=2)            # remove cells along a path through the axes
pen.cut((2, -2, 5), r=2)
pen.cutcommit()                     # split what came apart

hit = scene.pick(mouse_x, mouse_y)  # combine with picking to draw on a surface
if hit:
    pen.down(hit.point)
```

### Models

`session.styler.model('ship.glb', size=20)` turns a 3D model into a sprite of cells. It reads glTF 2 (`.glb` and `.gltf`, with node transforms, skins in their bind pose, material and vertex colours and base colour textures), Wavefront OBJ (with `.mtl` diffuse colours), STL, PLY and OFF, from a path or from the file's bytes. `filled=True` fills closed models, `color=` overrides the model's colours, `char=` picks the cell character and `up='z'` stands up models whose up axis is `z`, common for STL. Animations, morph targets, OBJ textures and Draco or meshopt compression are not supported.

Large models load in the [background](#background-loading).

### Camera collision and pathfinding

```python
scene.camera.avoid(hero, distance=40)        # call each frame: pulls the eye in front of walls
path = scene.pathfind(start, goal, ignore=[hero], ground=True)   # list of cells over every scene axis, or None
```

`partial=True` returns the way to the closest reachable cell when the goal can't be reached. `flat=True` stays on the start's height, which is much faster on open floors. `ground=True` walks on solid cells and climbs one cell steps; without it the path may fly. `size=(w, h, d, ...)` gives the mover's size in cells; `start`, `goal` and the path are its lowest corner on each axis, or its middle cell with `center=True`.

### Geometry on every axis

Every plane-only helper on `transform` has a counterpart of the same name under `transform.volume` that works over all the axes of the scene (`scene.axes`), for flat objects and for objects with a `sprite`, turned or not. Points are tuples `(x, y, z, w, ...)`; a point with fewer values than the scene has axes lands in the object's own layer for the missing ones.

| Plane | Every axis | Returns |
|-------|------------|---------|
| `cells(mode)` | `volume.cells(mode)` | set of `(x, y, z, ...)` cells |
| `collides(objs, mode)` | `volume.collides(objs, mode)` | `{object: overlapping cells}` |
| `normal(other)` | `volume.normal(other)` | unit vector pointing out of `other`, or `None` |
| `tolocal(pixels)`, `toworld(pixels)` | `volume.tolocal(points)`, `volume.toworld(points)` | sets of points |
| `worldcells()`, `_world_to_rtext_all(x, y)`, `rtext_to_world(c, r)` | `volume.worldcells()`, `volume.world_to_rtext(point)`, `volume.rtext_to_world(coord)` | world cells, sprite coordinates `(c, r, *layers)` |
| `extent(local)` | `volume.extent(local)` | `(centre, half sizes)` |
| `xlen()`, `ylen()` | `volume.size()` | length along every axis |
| `pivot(local)` | `volume.pivot(local)` | the point the object turns about |
| `forward(move, offset, angle)` | `volume.forward(move, offset, angle, turns)` | step along the heading |
| `point(tx, ty)`, `aim(obj)` | `volume.point(*target)`, `volume.aim(obj)` | unit direction vector |
| `approaching(normal)`, `bounce(normal)` | `volume.approaching(normal, heading)`, `volume.bounce(normal, heading, incoming_only)` | `bool`, reflected heading |
| `cut(x, y, r, shape)`, `cutpoints(...)` | `volume.cut(point, r, shape)`, `volume.cutpoints(points, r, shape)` | `True` when cells were removed |
| `split()`, `splitat(walls)` | `volume.split()`, `volume.splitat(walls)` | splits into connected pieces |

In N dimensions a heading is a unit vector instead of an angle. `volume.heading()` is the direction the object faces: its `rotation` about `z` followed by its `turns`. Vectors are in world units (a row or a layer step is 1, a column is `aspect`), so `volume.forward`, `volume.point`, `volume.normal` and `volume.bounce` can be combined directly.

```python
heading = ball.transform.volume.heading()
hit = ball.transform.volume.normal(wall)
if hit is not None and ball.transform.volume.approaching(hit, heading):
    heading = ball.transform.volume.bounce(hit, heading)

dx, dy, dz = ship.transform.volume.forward(2)
direction = ship.transform.volume.aim(target)

block.transform.volume.cut((10, 4, 2), r=3)
block.transform.volume.split()
```

`shape` is `'sphere'` (default), `'cube'` or `'diamond'`, with `r` in world units. Cutting and splitting a sprite object keep every remaining cell where it was, whether or not the object is rotated or turned; pieces keep the velocity along every axis. Flat objects without a sprite are cut and split exactly like `cut` and `split` do. Sprite coordinates are the `(column, row, layer, ...)` keys of `sprite.cells`.

### Collisions along an extra axis

- `scene.physics.solidaxes = ('w',)` makes those axes part of collisions (empty by default, so nothing changes).
- Bodies then collide only where they overlap on every solid axis, each cell being one unit thick, and their cells also meet in `x` and `y`. Velocity and gravity along a solid axis are swept with collisions, fire `ontouch` and rebound with `bounciness` and mass.
- Since `z` is also the automatic draw order, give objects explicit `z` values before making it solid.
- `slope` and `friction` apply on every solid axis too: a contact takes its normal from the shapes in each plane of the collision axes, so a ramp or an angled wall in `x` and `z` behaves as one in `x` and `y`, and a body moving along a wall keeps its speed along it. As in flat scenes, the slope is read from the one object that is touched, so build a ramp as one sprite.
- Contacts along extra axes move bodies without turning them. A `joint` keeps the offset its two objects had on each solid axis when they were linked. Scenes with solid axes use the Python physics path.

### Exact decimal coordinates

Positions, velocities and the camera can be `decimal.Decimal` values. The engine converts them once, when they are set, to `ttyengine.exact.Dec`, a `Decimal` that also mixes with floats and integers, floors on `//` and `%` like a float, and compares a float by its shortest representation (`Dec('0.1') == 0.1`). Movement, collisions, joints, lights and the camera then accumulate without binary rounding, so ten steps of `0.1` give exactly `1.0`.

```python
from decimal import Decimal

obj = scene.obj().create('##', Decimal('1.5'), Decimal('2.25'), xvel=Decimal('0.1'))
scene.camera.transform.x = Decimal('0.5')
```

Trigonometry and square roots still go through floats, and their results are converted back with `repr`. The first `Dec` created in a process switches the native core off for the whole process, because the core works in `f64`; frame rate is then that of the pure Python path. Programs that never use Decimal are unaffected and pay no cost.

## Performance

### Native core

The engine ships an optional core written in Rust (`ttyengine._native`). It runs the physics step, the compositor (painting, transparency, glow, lighting, the diff against the previous frame) and the rotation rasterizer, and gives the same results as the Python code, only faster: physics with many moving bodies is about 20 to 25 times faster, and rendering a large scene several times. Without it the engine runs entirely in Python, so nothing breaks, but heavy scenes lag much sooner.

Prebuilt wheels contain the core and need nothing else. The current release has wheels for Linux (x86-64 and arm64, glibc and musl), macOS (Intel and Apple silicon) and Windows (x86-64). If pip cannot find a wheel, or you install from the repository, pip builds the core from source, which needs a Rust toolchain. **If no toolchain is found, pip still installs the engine and silently leaves the core out.**

#### Checking and building

Check whether it is active:

```sh
python -c "import ttyengine._native"
```

No output means the core is built. `ModuleNotFoundError` or `ImportError` means you are running pure Python.

To get it, install Rust (1.63 or newer; it is tested with current stable), then reinstall:

- **Windows:** download and run `rustup-init.exe` from [rustup.rs](https://rustup.rs). When it asks for the Visual Studio C++ Build Tools, install the "Desktop development with C++" workload, then accept the default Rust installation.
- **macOS:** run `xcode-select --install` for the command line tools, then `curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh`.
- **Linux:** install a C compiler (`sudo apt install build-essential` on Debian and Ubuntu), then run the same `curl ... | sh` command as on macOS.

Open a new terminal afterwards and check that `cargo --version` works. Then rebuild the engine, with `-v` so a compile error is shown instead of hidden:

```sh
pip install --force-reinstall --no-cache-dir -v git+https://github.com/asard6348/tty-engine
```

For a clone of the repository, `pip install -e .` builds the core next to the sources. Run it again after changing a `.rs` file under `native/`. `cd native && cargo build --release` builds it without pip; copy the result (`lib_native.so`, `lib_native.dylib` or `_native.dll`) to `ttyengine/_native.abi3.so` (`.pyd` on Windows), and delete any older `_native*` file in that folder first, because an old one is picked up before a new one.

Set the environment variable `TTYENGINE_PURE=1` to force the pure Python code, for example to compare speed or to rule the core out when debugging. Parts the core does not support (a touch callback that is not marked [pure](#pure-and-stateless-callbacks), joints, solid axes, a rotated camera or projected scene) fall back to Python automatically for that body or frame. See [`native/README.md`](native/README.md) for what is native and what is not.

### Pure Python mode

The core keeps a native copy of body state, which writes to engine internals would not update. The engine therefore switches itself to pure Python when your own code makes such writes.

#### What triggers it

- On the first tick (and whenever new modules are imported) the project's source files are scanned for assignments, `del`, item stores, mutating calls (`append`, `update`, ...) and `setattr` on underscore attributes the engine defines.
- Reading internals is fine, and so is `_ghosts`.
- Modules that import `unittest` or `pytest` are not scanned.
- When something is found you get one `RuntimeWarning` naming the file and line, and the whole process runs pure from then on.

#### Controlling it

- To keep the core anyway, mark the line with `# ttyengine: native-ok`, call `ttyengine.purity.allow_internal('_name')`, or set `TTYENGINE_AUTOPURE=0`.
- To force pure Python: set `TTYENGINE_PURE=1`, add a `# ttyengine: pure` comment to a module, or call `ttyengine.purity.force()`.
- The scan is static, so `getattr`-built names and code generated at run time are not seen.

#### Being told about it

- The `RuntimeWarning` is only raised when stderr is not the game's own terminal (a redirected stderr, tests, CI); on a terminal in use the message is held back and written once when `Session.run` returns, so it never lands in the middle of a frame.
- The switch is also shown as the first line of the `Session.debug()` window, whether that window was opened before or after the switch.
- `ttyengine.purity.is_active()` and `ttyengine.purity.cause()` tell a game about it, and `ttyengine.purity.onswitch(callback)` calls `callback(cause)` when it happens (immediately if it already has).
- The engine never opens a window by itself.

### Native functions

`@ttyengine.native` compiles a plain numeric Python function to compact bytecode that runs inside the prebuilt native core, with no compiler needed on your machine. The result is the same as the Python function bit for bit, and the Python function is always kept: anything the compiler or the VM cannot handle runs the original code instead.

```python
import math
import ttyengine

@ttyengine.native
def sag(x: float, spread: float, steps: int) -> float:
    total = 0.0
    for i in range(steps):
        d = x - i * spread
        if d > 0.0:
            total += math.sqrt(d) * 0.5
    return total

sag(12.5, 0.25, 40)
```

- **What is supported.** Parameters and the return value annotated `int`, `float` or `bool` (or a tuple of them, `-> (float, float)`), local variables of one type each, `+ - * / // %`, bit operations on ints, comparisons (chained too), `and`/`or`/`not`, `if`/`elif`/`else`, conditional expressions, `while`, `for ... in range(...)`, `break`, `continue`, `return`, `abs`, `min`, `max`, `int`, `float`, `round`, `math.sqrt`, `math.floor`, `math.ceil`, `math.fabs`, `math.pi`, and module level numeric constants. Ints are 64-bit inside the VM.
- **What is not.** `**`, strings, lists, objects and attributes, calls to other functions, closures, default arguments, `*args`. The first rejection reason is stored on the function: `ttyengine.nativefn.reason(fn)` returns it (or `None` when compiled), and `@ttyengine.native(strict=True)` raises `NativeError` with it instead.
- **Exact types.** The VM runs only when every argument has exactly the annotated type, so pass `2.0` for a `float` parameter, not `2`. Anything else (an int for a float, a huge int, a keyword argument, an arithmetic overflow, a division by zero, a negative square root) runs the original function, which then returns or raises exactly what it always did. `fn.calls` and `fn.fallbacks` tell you how often the VM ran.
- **Globals.** A module level number used inside the function is read when the function is compiled and checked on every call; if it was reassigned, that call runs in Python.
- **When it pays.** A call costs a fixed 40 ns or so more than a Python call, so a function that is only a few operations gets slower. Loops with real arithmetic in them run about 2.5 to 3.5 times faster on Python 3.13 (more on older Pythons). Measure with your own function before keeping it.
- **Marking callbacks.** `@ttyengine.native(stateless=True)` does what `@ttyengine.stateless` does (see [Pure and stateless callbacks](#pure-and-stateless-callbacks)) and `@ttyengine.native(pure=True)` what `@ttyengine.pure` does, so one decorator covers both. A function that cannot be compiled, such as a ghost function that reads attributes of the other object, still gets the mark and stays plain Python. `ttyengine.stateless` and `ttyengine.pure` keep working unchanged.
- `TTYENGINE_PURE=1` turns the decorator into a no-op that records the reason. Long loops release the interpreter lock and can still be interrupted with Ctrl+C.

### Background loading

Large assets load while the game keeps running. This is the default, and `progressive=False` waits for the whole result instead.

#### Images and models

- `session.styler.model` and `session.styler.image` return a loader that already has the final size.
- `styler.scale`, `styler.rotate`, `transform.text` and `transform.sprite` take a loader too. Pass it to `create()` and the object fills in while the game runs: on a thread with the native core, or a few milliseconds per `scene.tick()` without it.
- `load.done` tells whether it has finished, `load.wait()` blocks until it has and `load.attach(obj)` shows it on an existing object.
- Reading the file and finding the size still block.

#### Sounds

- `load`, `tone` and `melody` are progressive.
- Reading `left` or `right` waits until the sound is complete; call `sound.wait()` before reading `frames`.
- The call returns once the first part is ready and the rest is loaded on a thread, so it can be played at once. A voice that catches up waits in silence, and loops start once the end is known.
- `sound.done` tells whether it has finished, `sound.wait()` blocks until it has and `sound.error` holds what went wrong.
- Until a compressed file is done, `duration` is only what has been loaded.

## Debugging

### Debug window

`session.debug()` (or `scene.debugger.open()`) opens a second terminal window next to the game; `session.undebug()` closes it. Nothing is opened unless you ask for it, and the engine itself only needs `ttyengine/debug.py`, not the launcher.

- **Info.** Whatever you assign to `session.dinfo` or `scene.debugger.info` (a string, a dict of `name: value` lines, or a list) is shown in the window and refreshed on every assignment. The state of the automatic pure Python switch is shown on the first line.
- **Errors.** A runtime error in the simulation, including errors raised in other threads, is shown with its traceback in the window, which then waits for Enter. Without a debug window the error is shown after the simulation stops, as before.
- **Menu.** The last row of the window is a menu driven by keys typed in that window: `p` pause/resume, `n` step over, `s` step into, `o` step out, `q` close the window. The keys are read with the terminal fallback tier of `input_handler`, so no extra package is needed.
- **Pausing.** Pausing freezes the whole simulation: every world of every session in a `Simulation` stops (handle `update` callbacks, `scene.tick`, physics, joints, lights), handle clocks and timers are held, rendering stops so the last frame stays on screen, and each session's sound mixer is paused. A mixer you had paused yourself stays paused after resuming. The game window keeps reading input. Closing the window while paused resumes everything.
- **Stepping.** *Step over* runs one whole frame and pauses again. *Step into* runs one frame but stops before every body's physics step and every joint/light step, showing which one in the menu; `n` or `s` moves to the next stop. *Step out* finishes the frame and pauses. `p` at a stop resumes running. Stepping runs the exact same physics code as a normal frame, so the results are identical to an unpaused run; during *step into* the native core is bypassed for that frame, one body at a time.
- **Games that call `scene.tick()` themselves** can honour the pause with `if scene.debugger.frame(): scene.tick()`.

### Error reporting

An uncaught error inside the engine (a handle, a callback or the main loop) restores the terminal, prints the traceback to `stderr` and exits with code 1. Colors and screen clearing are used only when `stderr` is a terminal, so redirected output stays plain.

On Windows, a console opened by double-clicking a script closes as soon as the script exits, which hides the traceback. The engine then waits for Enter before exiting. This is detected automatically, and you can override it with the `TTYENGINE_HOLD` environment variable (`auto`, `always` or `never`).

The same reporting is available for code outside the engine:

```python
from ttyengine import errors

errors.install()

errors.attempt(risky, fatal=False)
```

`errors.install()` replaces `sys.excepthook` so any uncaught exception is printed and, where needed, held open. `errors.attempt(func, fatal=False)` reports an exception and returns `None` instead of exiting. Both accept `hold=True`, `hold=False` or `hold='auto'`, and `attempt` also accepts a `code` for the exit status.

## Examples

Every example below is a complete program. Press `x` to exit, or `Ctrl+C` in the title example, which sets no exit key.

### Move a character with the arrow keys

```python
from ttyengine import start

class main:
    def start(self, scene, session):
        self.hero = scene.obj().create('@', 20, -8)
        session.inp.onpress('x', lambda: setattr(session, 'running', False))

    def update(self, session):
        held = session.inp.held
        t = self.hero.transform
        if held('left'):  t.x -= 1
        if held('right'): t.x += 1
        if held('up'):    t.y += 1
        if held('down'):  t.y -= 1

start(main)
```

### A bouncing ball

```python
from ttyengine import start

def main(scene, session):
    scene.physics.gravity = (0, -1)
    scene.obj().create('O', 20, -1, bounciness=0.8)
    scene.obj().create('#' * 60, 0, -15, dynamic=False)
    session.inp.onpress('x', lambda: setattr(session, 'running', False))

start(main)
```

### Text that follows the mouse

The handler moves the object by the distance between its center and the mouse. Assigning an absolute position would not work here, because `center()` already includes the object's current position. Pass `local=True` to `center()` or `extent()` to get the values relative to the object's own position instead.

```python
from ttyengine import start

def main(scene, session):
    label = scene.obj().create('hi', 10, -5)

    def follow(x, y):
        t = label.transform
        cx, cy = t.center()
        t.x += x - cx
        t.y += -y - cy        # mouse rows count down, world y counts up

    session.inp.onmouse('move', follow)
    session.inp.onpress('x', lambda: setattr(session, 'running', False))

start(main)
```

### A trigger zone with a sound

```python
from ttyengine import start

class main:
    def start(self, scene, session, sound):
        self.player = scene.obj().create('@', 2, -8, xvel=0)
        zone = scene.obj().create('[ ]', 30, -8, dynamic=False, phantom=True)

        self.player.physics.ontouch(lambda other: sound.beep(660), once=False)
        session.inp.onpress('x', lambda: setattr(session, 'running', False))

    def update(self, session):
        held = session.inp.held
        self.player.physics.xvel = (1 if held('right') else 0) - (1 if held('left') else 0)

start(main)
```

### A styled title that fades out

```python
from ttyengine import start

def main(scene, session):
    title = scene.obj().create(
        session.style('TTY ENGINE', font='slant', color='cyan'), 4, -3)
    title.transform.fade(0, time=3, delay=1, discard=True)

start(main)
```

### A camera that follows the player

```python
from ttyengine import start

class main:
    def start(self, scene, session):
        self.hero = scene.obj().create('@', 0, -8)
        for i in range(0, 400, 20):
            scene.obj().create('|', i, -8)         # markers to show the scrolling
        session.inp.onpress('x', lambda: setattr(session, 'running', False))

    def update(self, session):
        held = session.inp.held
        self.hero.transform.x += (1 if held('right') else 0) - (1 if held('left') else 0)

    def final(self, scene):
        scene.camera.follow(self.hero, smooth=6)

start(main)
```

## Configuration

### Session settings

Settings are passed to `start()`, `Session()` or `run()`, and are stored as attributes on the session, so many of them can also be changed while it is running.

| Setting | Default | Meaning |
|---|---|---|
| `mouse` | `True` | Report mouse clicks, drags and motion. |
| `vsync` | `True` | Present each frame as one synchronized update (terminals such as kitty then paint it all at once instead of progressively) and in step with the display's refresh. On Windows the compositor waits for the desktop compositor's vertical blank; on other systems it locks presentation to the detected refresh rate with a fixed-phase clock, since a terminal has no direct access to the display. |
| `refresh` | `None` | Display refresh rate in Hz (24 to 1000) used by `vsync`. `None` detects it, falling back to 60. The `TTYENGINE_REFRESH` environment variable overrides detection. Setting it also makes Windows use the timer instead of the desktop compositor. |
| `fullscreen` | auto | Use the alternate screen. By default this is chosen from whether the engine draws in the whole terminal or only a region. |
| `hidecursor` | auto | Hide the text cursor while running. |
| `no_color` | `None` | `True` strips color codes from all output. Any value other than `None` overrides the `NO_COLOR` environment variable. |
| `optimize` | `True` | Switch the terminal into the modes the engine needs (raw input, hidden cursor, no line wrapping, synchronized output). |
| `pausephysics` | `False` | Stop physics for every world. |
| `pauserendering` | `False` | Stop drawing for every world. |
| `region` | `None` | The part of the terminal the engine draws in: a `ttyengine.region` preset, `(x, y, width, height)`, a dict such as `{"top": 1, "bottom": 1}`, or `None` for the whole terminal. See [Regions](#regions). |
| `autoterm` | `True` | Keep each scene's canvas size in sync with the region. The size is applied when a world is created and again every frame. |
| `autodim` | `True` | Keep each scene's view in sync with its canvas, or with the world's own `region` when it has one. It is applied when a world is created and again every frame. |
| `autobg` | `True` | Fill the background automatically. |
| `outerbg` | `True` | Fill the area outside the region with the background color. |
| `autofps` | `True` | Tie each scene's maximum frame rate to the measured terminal latency. |
| `clearonstop` | `True` | Clear the screen, or just the region when the engine draws in part of it, when the session stops. |

#### Constructor options

These are accepted by `Session()` only:

| Option | Meaning |
|---|---|
| `inp=False` | Disable the input system (`session.inp` becomes `None`). |
| `sound=False` | Disable audio (`session.sound` becomes `None`). |
| `style=False` | Disable the styling layer. |
| `watchfocus`, `trackmotion` | Control whether terminal focus changes and mouse motion are tracked. |
| `ffmpeg` | Path to an ffmpeg executable for audio and image decoding. It applies even with `sound=False`. |
| `backend`, `repeatdelay`, `repeatrate` | Which keyboard backend to use and how a held key repeats. See [Input backends](#input-backends). |

### Environment variables

| Variable | Effect |
|---|---|
| `NO_COLOR` | Strip color codes from all output, see [Colors and ANSI wrapping](#colors-and-ansi-wrapping). |
| `TTYENGINE_ANSI_PREFIX`, `TTYENGINE_ANSI_SUFFIX` | Text put around every ANSI code. |
| `TTYENGINE_PURE` | `1` forces pure Python. |
| `TTYENGINE_AUTOPURE` | `0` keeps the native core when engine internals are written to. |
| `TTYENGINE_REFRESH` | Display refresh rate used by `vsync`. |
| `TTYENGINE_FFMPEG`, `FFMPEG_BINARY`, `FFMPEG_PATH` | Path to an ffmpeg executable. |
| `TTYENGINE_ALSA_DEVICE` | ALSA playback device (`default` if unset). |
| `TTYENGINE_HOLD` | `auto`, `always` or `never`: wait for Enter after an error. |

### Colors and ANSI wrapping

Set the `NO_COLOR` environment variable to any non-empty value to strip color codes from everything the engine writes. Attributes such as bold are kept. `start(no_color=True)`, `Session(no_color=True)` and `Compositor(no_color=True)` do the same per instance, and any value other than `None` overrides the environment.

Every ANSI code can be surrounded by a prefix and a suffix, both when the engine writes it and when it reads it from your text. Set them with the `TTYENGINE_ANSI_PREFIX` and `TTYENGINE_ANSI_SUFFIX` environment variables (backslash escapes such as `\001` are decoded) or in code:

```python
from ttyengine import ansi

ansi.set_wrapper(prefix='\x01', suffix='\x02')
```

A value of `None` falls back to its environment variable, and both are empty by default.

## License

TTY Engine is licensed under the [Mozilla Public License 2.0](LICENSE). Bundled FIGlet fonts and code are covered by `ttyengine/figlet-LICENSE.txt`.
