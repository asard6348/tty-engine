# Native core

The optional Rust extension (`ttyengine._native`) and the plan for moving the rest of the
per-frame work into it. The engine always runs without it; `TTYENGINE_PURE=1` forces the
pure Python path.

## Installing and building

Prebuilt wheels contain the core. Without one, pip builds it from source and needs a Rust
toolchain; **without a toolchain pip still installs the engine and silently leaves the core
out** (the extension is declared `optional = true` in `pyproject.toml`).

Check:

```
python -c "import ttyengine._native"
```

No output means the core is there. An `ImportError` means pure Python.

Install Rust (1.63 or newer, matching `rust-version` in `native/Cargo.toml`; tested with stable):

- Windows: run `rustup-init.exe` from https://rustup.rs and install the Visual Studio C++ Build
  Tools (the "Desktop development with C++" workload) when it asks.
- macOS: `xcode-select --install`, then `curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh`.
- Linux: a C compiler (`sudo apt install build-essential`), then the same `curl ... | sh` line.

Open a new terminal so `cargo` is on `PATH`, then rebuild. `-v` makes pip show a compile error,
which it hides otherwise:

```
pip install --force-reinstall --no-cache-dir -v git+https://github.com/asard6348/tty-engine
```

Working on a clone:

```
pip install -e .
```

builds the extension next to the sources and rebuilds it whenever it is run again. To build
without pip:

```
cd native
cargo build --release
cp target/release/lib_native.so ../ttyengine/_native.abi3.so
```

Use `lib_native.dylib` on macOS and `target/release/_native.dll` copied to
`ttyengine/_native.pyd` on Windows. Delete any other `_native*` file in `ttyengine/` first: a
stale `_native.abi3.so` is imported before a newer `_native.<tag>.so`. Rebuild after every
`git reset`, `checkout` or `pull` that touches `native/`, because the compiled file is not
tracked and an old one can disagree with the Python code.

`TTYENGINE_PURE=1` forces the pure Python path. `Compositor.native = False` turns the native
compositor off for one compositor.

`ttyengine.purity` switches to the pure path at run time when project code writes to engine
internals (see the main README). It nulls the same module-level handles as `TTYENGINE_PURE=1`
and lets live scenes fall back to Python for the following ticks.

## The rule every stage follows

1. The native path must produce results that are **bit-identical** to the Python path.
2. Anything it does not handle is detected **before any side effect** and the unchanged Python
   path runs instead (the physics step works this way: it journals every change and rolls back
   on a bail-out).
3. Both paths stay in the repository for good. The Python path is the specification and the
   fallback for platforms without a wheel.
4. A stage is only done when the parity tools below show no difference.

## What is native today

| Part | Where | Notes |
| --- | --- | --- |
| Broadphase grid | `native/src/lib.rs` | `Broadphase.near` |
| Contact kernels | `native/src/kernels.rs` | normals, contact points, minimum translation |
| Compositor paint and emit | `native/src/canvas.rs` | sprite grids compiled once and cached by identity; paints (transparency and glass included), accumulates light halos, diffs against the front buffer and builds the escape sequences; style transitions and each distinct blended cell come from Python once and are cached |
| Compositor mirror | `native/src/canvas.rs` | per-object screen state, polled through `_rev`; moved objects with plain text, no tint and no lighting are updated by `store_move` without any per-object Python |
| Light shading | `native/src/shade.rs` | the per-cell part of `shade` and `_shadowed` (flat scenes, no alpha colours) |
| Rotation rasterizer | `native/src/raster.rs` | one `transform.rotate` miss |
| Projected faces | `native/src/voxel.rs` | the per-cell sampling of the faces of one object in a projected scene |
| Physics step | `native/src/world.rs` | mirrors body state, runs sweep, collisions, solver, depenetration and probe; a tick steps every moving body and writes the results back in one call (`World.step_run`); rotation runs in Python between the two native phases |

Falls back to Python per body, per frame, when a body needs a touch callback that is not marked `pure`,
a callable ghost that is not marked `stateless` (or that takes the overlapping cells), a joint, an extra `onchange` listener, solid axes, or coordinates
beyond ±1e11. The batched step also falls back for a body whose `physics()` method is replaced on
the instance or the class, and for remote objects.

Still Python: object, component and transform storage, property access, `Scene.tick` orchestration,
touch and `onchange` callbacks, joints, humanoids, light bookkeeping, sound, input, the launcher
loop, image and text parsing, the rotated camera and projected (3D) scenes, and all user callbacks.

## Where a frame goes

Measured on one shared sandbox core with `time.process_time`, so treat the milliseconds as
unreliable (identical code varied by up to 2x between runs) and the ratios as rough.

| Scene (200x50 terminal) | Native | Pure Python |
| --- | --- | --- |
| 3000 static objects + 300 moving bodies | tick 1.7 ms, render 1.2 ms | not measured |
| same, camera scrolling every frame | tick and render 6 ms | tick and render 17 ms |
| 300 moving bodies, no static objects | tick 1.1 ms | tick 28 ms |
| 3000 bodies piled in the same area | tick about 110 ms | not measured |

About 4 us of a native tick per moving body is the Rust step itself. The pile is dominated by
contacts between bodies, which grow faster than the body count, and is slow in pure Python too.
What remains in a render at 3300 objects is mostly polling every transform for changes
(`store_poll`, about 0.4 ms) and the native compose (about 0.5 ms).

## Why point ports stop paying

These were measured or ruled out, not guessed:

- A native `compose` or rasterizer on its own saves 6-10% of a frame, because the data it works
  on (cell tuples, style strings, per-object dicts) lives in Python and every call converts it.
- A spatial index for shadow boxes matched the original exactly but showed no measurable gain.
- Skipping resting bodies is exact, but the per-tick refresh that would also have to be skipped
  costs more than the step.

A 10x change needs Rust to **own** the data, so Python only pushes what changed.

## Target architecture

- Rust owns a visual store: per object its cells, position, layer and flags; per scene its
  camera, lights and view. Python pushes an update only when a transform's text, style,
  rotation or position changes (the `_change` and `_dirty` hooks already exist for this).
- Rust builds the back buffer, draws it, diffs it against the front buffer and returns the ANSI
  string. Style transitions that are expensive to derive (`ansi.color_step`) are computed in
  Python on a cache miss and cached on the Rust side.
- Python keeps the public API, callbacks, parsing of styled text into cells, and every feature
  the native renderer does not support yet (the frame falls back as a whole).

## Stages

Each stage widens what the native renderer accepts. Anything outside it falls back to the
Python compositor for that frame.

| Stage | Adds | Expected effect |
| --- | --- | --- |
| R1a (done) | native paint and emit for plain frames: coloured text objects, camera, layers; falls back for a rotated camera and tmux | about 2x on render-bound frames; `sync` and `layers` are still Python |
| R1b (done for plain scenes) | `sync` and `layers` on the Rust side: a mirror of the per-object state, polled through `_rev`; used when nothing is projected or rotated | pan 7x, moving objects with a following camera 5x |
| R2 (partly done) | lit scenes: the mirror now works while lights are on, glowing halos included; an object's lit-text cache is keyed only on the lights that can reach it | static lights: following camera 3-4x; moving torch 2.75x, then another 1.2-1.4x from reach boxes. Native `shade` then made moving lights another 1.4-1.8x faster; glow halos are native since R3 |
| R3 (done) | alpha, glass and palette blending, and light halos, in Rust with Python blending each distinct cell once | transparent objects and glowing lights keep the native path |
| R4 (halos done) | rotated scenes (`turn`), projection | light halos are native; the rotated camera and projected scenes are the remaining Python renderer paths |
| R5 (rasterizer done) | rotation rasterizer and visual state owned by Rust | the rasterizer is native; transform and physics state still live in Python objects, so every property read or write is a Python call |
| R6 (physics done) | push-based change flags instead of polling every body each tick | a physics tick no longer scales with the number of idle objects (only changed bodies are synced, and `Scene.tick` visits only moving bodies and transforms with a fade or animation); the compositor still polls `_rev` per transform |

Expected end state: engine-side frame cost dominated by user Python code. User callbacks and
per-property Python calls (about 1 us each) stay Python, so "10x" applies to engine work, not to
a game's own update functions.

## R1b: how `sync` and `layers` use the Rust mirror

Measured after R1a on 500 static objects with a panning camera (1.28 ms per frame): `sync` 58%,
`layers` 22%, `_pack` 9%, native compose 3%. The remaining cost was Python bookkeeping per
object per frame, not drawing.

`state()` is plain camera arithmetic when nothing is lit: screen x is
`int((p[0] + vx - camx + 0.5) // 1)` and screen y is `-int((p[1] + vy - camy + 0.5) // 1)`, and the
text is `vtext`. So Rust keeps, per transform, `p[0] + vx`, `p[1] + vy`, the compiled grid, its
size, `z`, the last screen position and the last seen `_rev`, and:

- polls `_rev` natively to find the objects that changed (the same signal the Python loop used,
  so no new change hooks and no new places that can be forgotten),
- recomputes every screen position with the same float arithmetic when the camera moves, and
  returns the old and new rectangles,
- keeps the sprites in `z` order and hands them to `compose` directly.

Python only runs its per-object code for the objects that changed, then pushes the result.

The mirror is used only when no light is on, nothing is projected, the camera is not rotated,
ambient is at least 1, the roster and the colours are unchanged, and the world has at least 32
objects. It is dropped (positions written back into `known`) when any of that stops being true,
when more than a quarter of the objects changed in one frame, when an object becomes transparent,
or when the grid cache is evicted. After a drop it waits, with exponential back-off, before it is
built again, so a scene that keeps flipping does not pay for rebuilding it every frame.

`Compositor._sync_store` repeats the per-object body of `sync` for changed objects. If `sync` is
edited, edit both.

Bugs this design had and the tests that now cover them: a glass object was silently skipped
instead of forcing the Python painter, and cache eviction after the layers were built dropped a
mirror in use. See `tests/test_nativecanvas.py`.

## R2: what the lit-scene changes rely on

- The lit text of an object is a function of its world position, the ambient level, the colours
  and the lights that can reach it, never of the camera. Every change to a light, or to the objects
  that cast its shadows, bumps that light's `_version` in `light.step()`, which is part of the
  environment tuple the compositor already compares. So while the environment is unchanged, an
  idle object's text is unchanged and the mirror stays valid with lights on.
- `transform._lights_near` limits the lit-text cache key to the lights whose reach box could touch
  the object. The box is deliberately generous (the whole text rectangle, two cells per character),
  so it can include a light that does not reach but never omits one that does; `shade` applies the
  exact test afterwards. A light moving far away no longer recomputes every object.
- Glowing lights draw their halos in Rust (`Canvas.shine`, see the R3 row above), so the mirror stays on while a
  light glows.
- The mirror survives light changes. It remembers each light's `(id, _version, reach box)`; when
  that differs, `store_lit` returns the objects whose text rectangle touches an old or new box of a
  changed light, and only those go back through `state()`, plus whatever changed by `_rev`. The box
  itself is compared, not only the version, because `vx`/`vy` writes can move a light's origin
  without bumping it. It falls back when lights are reordered or more than half the objects are hit.
- A light whose `affect` rule is anything but a single object keeps the mirror off: a callable, tag
  or list can change its answer without any version changing.
- The per-cell part of `shade`, including `_shadowed`, is `shade.rs`. A `LightData` copies one
  light's settings and occupancy maps and is rebuilt only when `_occ`, the origin or `_version`
  changes, so the maps are converted once per light per change, not once per object.
- It returns "fall back" before doing anything observable for alpha styles and for colours that are
  not three numbers. Projected scenes and rotated faces never reach it. `Compositor.native = False`
  switches it off too.
- Distances go through Python's own `math.hypot` (its result differs from libm in the last bit),
  cached by offset.
- Still Python around it: choosing lights per object (`_active_lights`, `_affects`), `_prepare`,
  `parse_pixels`, `build_rows` and parsing the lit string again in the compositor.

## Rotation rasterizer

`raster.rs` does `layout`, both `render` calls and `build_rows` for one `transform.rotate` miss.
Python parses each distinct text once with `parse_pixels`; the `RotateSource` that results is cached
in `transform._SOURCES`, so a rotation passes only the matrices. Matrices are still computed by
`_matrices` in Python (see the macOS `sincos` problem). `round6` reproduces `round(x, 6)`.

Python still does the work when the transform fades or recolours (`_keeps_layout`), when `htext`
differs from `rtext`, for a non-finite matrix or an aspect outside 0.01 to 100, and for shapes whose
rotated box exceeds 2^20 cells. `_vrotate` and `_rotmaps` are Python only.

Measured: 3-7x per uncached rotation; mixed physics scenes 15-26% faster per frame.

## Checking a change

```
python tools/parity_frames.py > a.txt
TTYENGINE_PURE=1 python tools/parity_frames.py > b.txt
diff a.txt b.txt
python tools/parity_physics.py 0 60
```

`parity_frames.py` prints a digest of every rendered frame for 11 scenes (rotation, panning,
lit, physics, fog, multi-dimensional sprites). It can also compare two checkouts: run it with
`PYTHONPATH` pointing at each and diff the output. `parity_physics.py` runs random physics scenes
with callbacks and ghosts through both paths and reports any divergence.
