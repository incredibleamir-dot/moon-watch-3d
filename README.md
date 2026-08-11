# Moon Watch 3D - moon sighting app

[![GitHub](https://img.shields.io/badge/repo-incredibleamir--dot/moon--watch--3d-blue)](https://github.com/incredibleamir-dot/moon-watch-3d)

A standalone **3D moon sighting system**. The real positions of the Sun, Earth
and Moon are rendered as textured spheres (ModernGL + pygame) with the same
moon-sighting tools as the 2D
[`moon-watch`](https://github.com/incredibleamir-dot/moon-watch) app: a sunset
crescent survey (MABIMS 2023 / Danjon / Odeh 2006), a live-view panel and an
online NASA/JPL HORIZONS verification table - but no analysis charts. The
science is dressed in a futuristic HUD and a fully interactive 3D scene.

```
python moon_sight.py
```

The layout is resolution-independent and scales to fit any display, tuned for
**1920 x 1080**. It launches in a **window** by default (sized to fit your
desktop with the OS title bar and taskbar visible); drag the window edges to
resize, or press `F11` for true fullscreen.

## The story

It all started with [tiny-solarsystem](https://github.com/incredibleamir-dot/tiny-solarsystem)
-- a colourful solar system explorer I built for my four-year-old daughter
Aiman so she could see why day turns into night and why the Moon sometimes
disappears. That project proved a 3D scene of the Sun, Earth and Moon with
real textures, a neon HUD and a mouse-driven camera could make astronomy
tangible and fun.

Moon Watch takes the same 3D engine and retools it for a specific,
real-world problem: **predicting when the new crescent moon will
first become visible** -- the question that determines the start of
Ramadan and the dates of Eid. The 2D sibling
[`moon-watch`](https://github.com/incredibleamir-dot/moon-watch) handles
the heavy analysis (8,000+ historical sightings, MABIMS / Danjon / Odeh
criteria charts, NASA HORIZONS verification); Moon Watch 3D keeps the
science but wraps it in an immersive, interactive view of the solar
system you can rotate, zoom, and scrub through time.

## What you see

* **Textured Earth** with a day / night terminator lit by the Sun, on its
  true latitude / longitude axes.
* **The Moon** on its orbit ring; the ring turns **green where the moon is
  above your horizon** and grey where it is below.
* **The Sun** as a bright emissive sphere with an additive corona, placed at the
  true solar longitude.
* A **24-hour time slider** - scrub time, snap to sunset, play / pause and
  speed up the simulated clock (1x / 8x / 32x).
* The **moon sighting panel**: sunset, moonset, lag, moon age, illumination,
  arc of light, arc of vision, crescent width, the three visibility criteria
  and a plain-words verdict.
* A **live panel**: sun / moon altitude & azimuth, phase, elongation, real
  distances (AU for the Sun, km for the Moon), moonrise / moonset.
* A **NASA verification panel**: your sunset / moonset / moon-at-sunset values
  compared against the NASA/JPL HORIZONS ephemeris with PASS / FAIL per row.
* **Ramadan & Eid dates** from local crescent visibility, an **About** box and
  fullscreen mode.

All positions come from the vendored `astronomy.py` orbital model - no external
astronomy dependency. The HORIZONS check needs a network connection on demand.

## Screenshots

![Main window - 3D scene with sighting panel](shots_3d/app_window.png)

![Sun view - camera framed on the sun](shots_3d/sun_view.png)

![Moon view - camera framed on the moon](shots_3d/moon_view.png)

![Setup modal - date and location](shots_3d/setup_modal.png)

![Live panel - real-time Sun-Earth-Moon](shots_3d/panel_live.png)

![Verify panel - NASA HORIZONS check](shots_3d/panel_verify.png)

## Download & run

```
pip install -r requirements.txt
python moon_sight.py
```

* `pygame` - window / input / HUD
* `moderngl` - OpenGL rendering (through an off-screen FBO, so it also works
  headless for batch shots)
* `numpy` - matrix math

The `solarsystem` astronomy library is vendored in `vendor/solarsystem/` (the
same package used by the 2D app) and has no external dependencies.

## Controls

| Input               | Action                         |
|---------------------|--------------------------------|
| Drag on the 3D view | orbit the camera around the system |
| Mouse wheel         | zoom in / out                  |
| Drag / click the slider track | set the time of day    |
| `PLAY` / `Space`    | play / pause the sim clock     |
| `NOW` / `N` / `T`   | jump back to real time / today |
| `SUNSET`            | snap the slider to sunset      |
| `1x`                | cycle sim speed 1x / 8x / 32x  |
| `1`/`2`/`3` (`s`/`l`/`v`) | sighting / live / verify panels |
| `R`                 | reset the camera               |
| `F11` / `F` button  | toggle fullscreen              |
| Drag the window edge | resize (HUD re-scales live)   |
| `Esc` / quit button | close the app                  |

## Batch stills

Render still frames and exit without an interactive window:

```
python moon_sight.py --shot <dir>   # default dir: shots_3d
```

Writes into the chosen directory:

* `app_window.png` - full HUD at the default 1920x1080 layout
* `sun_view.png` - camera framed on the sun
* `moon_view.png` - camera framed on the moon
* `setup_modal.png` - the date & location setup dialog
* `panel_live.png`, `panel_verify.png` - the live and verify panels

## Scene scale

The scene is stylized (not to real scale) so everything stays visible:

| Object | Radius (scene units) | Position |
|--------|----------------------|----------|
| Earth  | 1.2                  | origin   |
| Moon   | 0.4                  | on orbit ring, radius 4.2 |
| Sun    | 2.4                  | distance 42 (true solar longitude, ecliptic plane) |

The camera orbits at distances 3.5-60; the Sun's size is proportional to the
scene, and zooming behaves with natural perspective.

## Files

| File   | Purpose |
|--------|---------|
| `moon_sight.py` | the app: HUD, panels, setup modal, 24h slider, taskbar, modals, `--shot` |
| `scene3d.py` | the 3D scene: shaders, spheres, halo, starfield, orbit ring, camera |
| `verification.py` | NASA/JPL HORIZONS check against `astronomy.evening_report` |
| `islamic.py` | Ramadan & Eid dates from local crescent visibility |
| `astronomy.py` | shared orbital model (sun / moon positions, phase, illumination) |
| `vendor/solarsystem/` | Paul Schlyter's planetary-position library (vendored) |
| `assets/*.jpg` | the three Solar System Scope textures (separate copy in this repo) |
| `shots_3d/` | example still frames |

## Credits

### Inspiration

This project grew out of
[tiny-solarsystem](https://github.com/incredibleamir-dot/tiny-solarsystem),
a kid-friendly solar system explorer built for a four-year-old's curiosity.
The 3D scene architecture, the neon HUD style and the textured-sphere
rendering approach all trace back to that first experiment.

### Orbital calculations

The orbital model is based on Paul Schlyter's
*[How to compute planetary positions](https://stjarnhimlen.se/comp/ppcomp.html)*,
vendored as the `solarsystem` package in this repo's `vendor/` folder. The
library is by **Ioannis Nasios** and is used with permission under the
**MIT license** (Copyright (c) 2020, Ioannis Nasios).

> If you use the solarsystem library in published work, please cite:
>
> ```bibtex
> @misc{nasios2026solarsystemvalidatedlightweightpython,
>       title={Solarsystem: A Validated Lightweight Python Package for Planetary
>              Positions and Solar-Lunar Event Calculations},
>       author={Ioannis Nasios},
>       year={2026},
>       eprint={2606.27055},
>       archivePrefix={arXiv},
>       primaryClass={astro-ph.EP},
>       url={https://arxiv.org/abs/2606.27055},
> }
> ```

The library computes:

* Heliocentric positions of the planets (Mercury ... Neptune, Pluto, Ceres,
  Eris, Chiron).
* Geocentric positions (Earth-based observations).
* Moon position, moonrise / moonset, lunar illumination.
* Sunrise / sunset for any location.
* Spherical / Cartesian, Ecliptic / Equatorial coordinate transforms.

### Textures

The Sun, Earth and Moon textures are the free equirectangular maps from
[Solar System Scope](https://www.solarsystemscope.com/textures/), licensed under
the [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) attribution
license and bundled in this repo's `assets/` folder:

* `assets/earth.jpg` - 2k earth day map
* `assets/moon.jpg` - 2k moon map
* `assets/sun.jpg` - 2k sun map

### Visibility criteria

Crescent visibility logic follows:

* **MABIMS 2023** - minimum arc of light 6.4 deg, minimum moon altitude 3.0 deg.
* **Danjon limit** - minimum arc of light 7.0 deg (thin-crescent visibility
  limit).
* **Odeh (2006)** - zones A-D from arc of vision, crescent width and
  elongation.

### HilalPy dataset

The analysis charts (in the 2D app) use the HilalPy `Final.csv` observation
database (8,004 night-sighting records).

### NASA / JPL HORIZONS

The verification panel queries the
[NASA/JPL HORIZONS](https://ssd.jpl.nasa.gov/hORIZONS/) ephemeris system
for independent cross-checks of sunset, moonset, moon altitude and
illumination.

## Requirements

```
pip install -r requirements.txt
```

* `moderngl>=5.12`, `pygame>=2.5`, `numpy>=1.26` (see `requirements.txt`).
