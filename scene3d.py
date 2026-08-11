"""scene3d.py - the 3D Sun-Earth-Moon scene used by the Moon Watch app.

Renders the real Sun / Earth / Moon positions (from ``astronomy.py``) as
textured spheres with ModernGL, plus a starfield and a horizon colour-coded
lunar orbit ring.  The viewport is fully parametrised so the app can run at
any window / fullscreen size.
"""

import datetime
import math
import os

import numpy as np
import moderngl

import astronomy

ROOT = os.path.dirname(os.path.abspath(__file__))

FOVY = 45.0
NEAR, FAR = 0.1, 300.0

R_EARTH = 1.2
R_MOON = 0.4
R_ORB = 4.2
SUN_DIST = 42.0
R_SUN = 2.4
SUN_GLOW = 6.6
TILT = math.radians(23.44)

STARFIELD = 700

# ---------------------------------------------------------------------------
# Shaders
# ---------------------------------------------------------------------------

SPHERE_VERT = """
#version 330
in vec3 in_position;
in vec3 in_normal;
in vec2 in_uv;
uniform mat4 u_model;
uniform mat4 u_view;
uniform mat4 u_proj;
uniform vec3 u_sun_pos;
out vec2 v_uv;
out vec3 v_normal;
out vec3 v_pos;
void main() {
    vec4 world = u_model * vec4(in_position, 1.0);
    gl_Position = u_proj * u_view * world;
    v_uv = in_uv;
    v_normal = mat3(u_model) * in_normal;
    v_pos = world.xyz;
}
"""

SPHERE_FRAG = """
#version 330
in vec2 v_uv;
in vec3 v_normal;
in vec3 v_pos;
uniform sampler2D u_tex;
uniform vec3 u_view_pos;
uniform vec3 u_sun_pos;
uniform float u_emissive;
uniform vec3 u_ambient;
out vec4 f_color;
void main() {
    vec3 n = normalize(v_normal);
    vec3 l = normalize(u_sun_pos - v_pos);
    vec3 col = texture(u_tex, v_uv).rgb;
    if (u_emissive > 0.5) {
        f_color = vec4(col * 1.7, 1.0);
        return;
    }
    float diff = max(dot(n, l), 0.0);
    vec3 v = normalize(u_view_pos - v_pos);
    vec3 h = normalize(l + v);
    float spec = pow(max(dot(n, h), 0.0), 20.0) * diff * 0.4;
    f_color = vec4(col * (u_ambient + diff) + vec3(spec), 1.0);
}
"""

LINE_VERT = """
#version 330
in vec3 in_position;
in vec3 in_color;
uniform mat4 u_view;
uniform mat4 u_proj;
out vec3 v_color;
void main() {
    gl_Position = u_proj * u_view * vec4(in_position, 1.0);
    v_color = in_color;
}
"""

LINE_FRAG = """
#version 330
in vec3 v_color;
out vec4 f_color;
void main() { f_color = vec4(v_color, 1.0); }
"""

QUAD_VERT = """
#version 330
in vec3 in_position;
in vec2 in_uv;
uniform mat4 u_model;
uniform mat4 u_view;
uniform mat4 u_proj;
out vec2 v_uv;
void main() {
    gl_Position = u_proj * u_view * u_model * vec4(in_position, 1.0);
    v_uv = in_uv;
}
"""

HALO_FRAG = """
#version 330
in vec2 v_uv;
uniform vec3 u_color;
out vec4 f_color;
void main() {
    vec2 p = v_uv - vec2(0.5);
    float d = length(p);
    float a = smoothstep(0.5, 0.0, d);
    a = pow(a, 3.0);
    f_color = vec4(u_color * a, a);
}
"""

STAR_VERT = """
#version 330
in vec3 in_position;
in vec3 in_color;
in float in_size;
uniform mat4 u_view;
uniform mat4 u_proj;
out vec3 v_color;
void main() {
    gl_Position = u_proj * u_view * vec4(in_position, 1.0);
    gl_PointSize = in_size;
    v_color = in_color;
}
"""

STAR_FRAG = """
#version 330
in vec3 v_color;
out vec4 f_color;
void main() {
    vec2 p = gl_PointCoord - vec2(0.5);
    float d = length(p);
    float a = pow(1.0 - smoothstep(0.0, 0.5, d), 2.5);
    f_color = vec4(v_color * a, a);
}
"""


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def sphere_arrays(stacks=40, sectors=72):
    """Unit-radius sphere; the real size is applied by model_matrix scale."""
    positions, normals, uvs, indices = [], [], [], []
    for i in range(stacks + 1):
        phi = math.pi * i / stacks
        for j in range(sectors + 1):
            theta = 2.0 * math.pi * j / sectors
            x = math.sin(phi) * math.cos(theta)
            y = math.cos(phi)
            z = math.sin(phi) * math.sin(theta)
            positions.append((x, y, z))
            normals.append((x, y, z))
            uvs.append((j / sectors, i / stacks))
    for i in range(stacks):
        for j in range(sectors):
            a = i * (sectors + 1) + j
            b = a + sectors + 1
            indices += [a, b, a + 1, a + 1, b, b + 1]
    pos = np.array(positions, dtype=np.float32)
    nrm = np.array(normals, dtype=np.float32)
    uv = np.array(uvs, dtype=np.float32)
    idx = np.array(indices, dtype=np.uint32)
    interleaved = np.hstack([pos, nrm, uv]).ravel()
    return interleaved, idx


def quad_arrays():
    v = np.array([
        (-1, -1, 0, 0, 0), (1, -1, 0, 1, 0),
        (1, 1, 0, 1, 1), (-1, 1, 0, 0, 1),
    ], dtype=np.float32)
    idx = np.array([0, 1, 2, 0, 2, 3], dtype=np.uint32)
    return v.ravel(), idx


def load_image(path, size=None, rgba=False):
    import pygame
    img = pygame.image.load(path)
    if size:
        img = pygame.transform.smoothscale(img, size)
    fmt = "RGBA" if rgba else "RGB"
    return pygame.image.tostring(img, fmt, True), img.get_size()


def make_texture(ctx, path, components=3):
    data, (tw, th) = load_image(path)
    tex = ctx.texture((tw, th), components, data)
    tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
    return tex


def look_at(eye, target, up):
    f = np.array(target, dtype=np.float32) - np.array(eye, dtype=np.float32)
    f = f / np.linalg.norm(f)
    s = np.cross(f, np.array(up, dtype=np.float32))
    s = s / np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4, dtype=np.float32)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[:3, 3] = [-np.dot(s, eye), -np.dot(u, eye), np.dot(f, eye)]
    return m


def perspective(fovy, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fovy) / 2.0)
    m = np.zeros((4, 4), dtype=np.float32)
    m[0, 0] = f / aspect
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = 2.0 * far * near / (near - far)
    m[3, 2] = -1.0
    return m


def model_matrix(pos, scale, rot_y=0.0, tilt=0.0):
    m = np.eye(4, dtype=np.float32)
    if rot_y:
        c, s = math.cos(rot_y), math.sin(rot_y)
        ry = np.eye(4, dtype=np.float32)
        ry[0, 0], ry[0, 2] = c, s
        ry[2, 0], ry[2, 2] = -s, c
        m = ry @ m
    if tilt:
        c, s = math.cos(tilt), math.sin(tilt)
        rx = np.eye(4, dtype=np.float32)
        rx[1, 1], rx[1, 2] = c, -s
        rx[2, 1], rx[2, 2] = s, c
        m = rx @ m
    m[:3, :3] *= scale
    m[:3, 3] = pos
    return m


def billboard_model(pos, scale, cam):
    eye = np.array(cam.eye(), dtype=np.float32)
    f = -eye / np.linalg.norm(eye)
    up = np.array((0.0, 1.0, 0.0), dtype=np.float32)
    r = np.cross(f, up)
    r = r / np.linalg.norm(r)
    u = np.cross(r, f)
    m = np.eye(4, dtype=np.float32)
    m[:3, 0] = r * scale
    m[:3, 1] = u * scale
    m[:3, 2] = -f
    m[:3, 3] = pos
    return m


def set_mat(prog, name, m):
    prog[name].write(np.ascontiguousarray(m.T).tobytes())


def phase_name(e):
    e = ((e + 180.0) % 360.0) - 180.0
    if abs(e) < 10:
        return "New Moon"
    if abs(abs(e) - 180.0) < 10:
        return "Full Moon"
    if abs(e) < 80:
        return "Waxing Crescent" if e > 0 else "Waning Crescent"
    if abs(e) < 100:
        return "First Quarter" if e > 0 else "Last Quarter"
    return "Waxing Gibbous" if e > 0 else "Waning Gibbous"


def compute_state(now, lat, lon, tz):
    """Positions for an arbitrary UTC instant (real-time or a simulation)."""
    jd = astronomy.jd_utc(now)
    lon_s, lat_s, dist_s = astronomy.sun_ecliptic(jd)
    lon_m, lat_m, dist_m = astronomy.moon_geocentric(jd)
    elong = astronomy.elongation(lon_m, lat_m, lon_s, lat_s)
    s_alt, s_az = astronomy.sun_alt_az(jd, lat, lon)
    m_alt, m_az = astronomy.moon_alt_az(jd, lat, lon)
    age_h = astronomy.moon_age_hours(jd)
    illum = astronomy.illumination(elong, dist_m, dist_s)
    d = (lon_m - lon_s) % 360.0
    if d > 180.0:
        d -= 360.0
    local = now + datetime.timedelta(hours=tz)
    gmst = (280.46061837 + 360.98564736629 * (jd - 2451545.0)) % 360.0
    return {
        "jd": jd, "now": now, "local": local,
        "lon_s": lon_s, "lat_s": lat_s, "lon_m": lon_m, "lat_m": lat_m,
        "illum": illum, "age_h": age_h, "elong": elong, "signed_e": d,
        "s_alt": s_alt, "s_az": s_az, "m_alt": m_alt, "m_az": m_az,
        "lat": lat, "lon": lon, "tz": tz, "gmst": gmst,
        "dist_m_er": dist_m, "sun_dist_au": dist_s,
    }


# ---------------------------------------------------------------------------
# Scene
# ---------------------------------------------------------------------------

class Camera:
    def __init__(self, aspect):
        self.yaw = 0.85
        self.pitch = 0.30
        self.dist = 10.5
        self.aspect = aspect

    def set_aspect(self, aspect):
        self.aspect = aspect

    def eye(self):
        cp = math.cos(self.pitch)
        return (self.dist * cp * math.cos(self.yaw),
                self.dist * math.sin(self.pitch),
                self.dist * cp * math.sin(self.yaw))

    def view(self):
        return look_at(self.eye(), (0, 0, 0), (0, 1, 0))

    def proj(self):
        return perspective(FOVY, self.aspect, NEAR, FAR)

    def reset(self):
        self.yaw, self.pitch, self.dist = 0.85, 0.30, 10.5


class Scene:
    def __init__(self, ctx, vw, vh):
        self.ctx = ctx
        self.vw, self.vh = vw, vh
        self.prog_sphere = ctx.program(
            vertex_shader=SPHERE_VERT, fragment_shader=SPHERE_FRAG)
        self.prog_line = ctx.program(
            vertex_shader=LINE_VERT, fragment_shader=LINE_FRAG)
        self.prog_halo = ctx.program(
            vertex_shader=QUAD_VERT, fragment_shader=HALO_FRAG)
        self.prog_star = ctx.program(
            vertex_shader=STAR_VERT, fragment_shader=STAR_FRAG)

        e, ei = sphere_arrays()
        self.earth_vao = ctx.vertex_array(
            self.prog_sphere,
            [(ctx.buffer(e), "3f 3f 2f", "in_position", "in_normal", "in_uv")],
            ctx.buffer(ei))

        m, mi = sphere_arrays(stacks=28, sectors=48)
        self.moon_vao = ctx.vertex_array(
            self.prog_sphere,
            [(ctx.buffer(m), "3f 3f 2f", "in_position", "in_normal", "in_uv")],
            ctx.buffer(mi))

        s, si = sphere_arrays(stacks=28, sectors=48)
        self.sun_vao = ctx.vertex_array(
            self.prog_sphere,
            [(ctx.buffer(s), "3f 3f 2f", "in_position", "in_normal", "in_uv")],
            ctx.buffer(si))

        q, qi = quad_arrays()
        self.halo_vao = ctx.vertex_array(
            self.prog_halo,
            [(ctx.buffer(q), "3f 2f", "in_position", "in_uv")],
            ctx.buffer(qi))

        ring = self.build_ring(None)
        self.ring_buf = ctx.buffer(ring)
        self.ring_vao = ctx.vertex_array(
            self.prog_line,
            [(self.ring_buf, "3f 3f", "in_position", "in_color")])

        stars = self.build_stars()
        self.star_vao = ctx.vertex_array(
            self.prog_star,
            [(ctx.buffer(stars), "3f 3f f", "in_position", "in_color",
              "in_size")])

        self.tex_earth = make_texture(ctx, os.path.join(ROOT, "assets",
                                                        "earth.jpg"))
        self.tex_moon = make_texture(ctx, os.path.join(ROOT, "assets",
                                                       "moon.jpg"))
        self.tex_sun = make_texture(ctx, os.path.join(ROOT, "assets",
                                                      "sun.jpg"))

        self.make_fbo(vw, vh)

        ctx.enable(moderngl.DEPTH_TEST)
        try:
            ctx.enable(moderngl.PROGRAM_POINT_SIZE)
        except Exception:
            pass

    def make_fbo(self, vw, vh):
        self.fbo = self.ctx.framebuffer(
            color_attachments=[self.ctx.texture((vw, vh), 4)],
            depth_attachment=self.ctx.depth_texture((vw, vh)))

    def resize(self, vw, vh):
        if (vw, vh) != (self.vw, self.vh):
            self.vw, self.vh = vw, vh
            self.make_fbo(vw, vh)

    def build_ring(self, state):
        pts = []
        for i in range(128):
            a = math.radians(360.0 * i / 128)
            alt = 0.0
            if state is not None:
                lon_t = math.degrees(a)
                alt = astronomy.ecl2alt_az(
                    lon_t, 0.0, state["jd"], state["lat"], state["lon"])[0]
            green = alt > 0.0
            col = (90, 255, 150) if green else (110, 120, 140)
            pts.append((math.cos(a) * R_ORB, 0.0, math.sin(a) * R_ORB,
                        col[0] / 255, col[1] / 255, col[2] / 255))
        return np.array(pts, dtype=np.float32).ravel()

    def update_ring(self, state):
        self.ring_buf.write(self.build_ring(state).tobytes())

    def build_stars(self):
        rng = np.random.default_rng(7)
        pts = []
        for _ in range(STARFIELD):
            v = rng.normal(size=3)
            v /= np.linalg.norm(v)
            v *= rng.uniform(80, 160)
            b = rng.uniform(0.25, 1.0)
            s = rng.uniform(1.5, 3.2)
            pts.append((v[0], v[1], v[2], b, b, b, s))
        return np.array(pts, dtype=np.float32).ravel()


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def render(ctx, scene, state, cam, view, proj):
    vw, vh = scene.vw, scene.vh
    fbo = scene.fbo
    fbo.use()
    fbo.clear(color=(0.0, 0.0, 0.0, 1.0), depth=1.0)
    ctx.viewport = (0, 0, vw, vh)
    ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)

    l_s = math.radians(state["lon_s"])
    sun_pos = (math.cos(l_s) * SUN_DIST, 0.0, math.sin(l_s) * SUN_DIST)

    sp = scene.prog_sphere
    set_mat(sp, "u_view", view)
    set_mat(sp, "u_proj", proj)
    sp["u_view_pos"].value = cam.eye()
    sp["u_sun_pos"].value = sun_pos

    rot = math.radians(state["gmst"])
    earth_m = model_matrix((0, 0, 0), R_EARTH, rot_y=rot, tilt=TILT)
    set_mat(sp, "u_model", earth_m)
    sp["u_tex"] = 0
    sp["u_emissive"] = 0.0
    sp["u_ambient"].value = (0.06, 0.07, 0.09)
    scene.tex_earth.use(0)
    scene.earth_vao.render(moderngl.TRIANGLES)

    l_m = math.radians(state["lon_m"])
    mx = R_ORB * math.cos(l_m)
    my = 0.0
    mz = R_ORB * math.sin(l_m)
    moon_m = model_matrix((mx, my, mz), R_MOON)
    set_mat(sp, "u_model", moon_m)
    sp["u_tex"] = 1
    scene.tex_moon.use(1)
    scene.moon_vao.render(moderngl.TRIANGLES)

    sun_m = model_matrix(sun_pos, R_SUN)
    set_mat(sp, "u_model", sun_m)
    sp["u_tex"] = 2
    sp["u_emissive"] = 1.0
    scene.tex_sun.use(2)
    scene.sun_vao.render(moderngl.TRIANGLES)

    ctx.depth_mask = False
    ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE)
    star = scene.prog_star
    set_mat(star, "u_view", view)
    set_mat(star, "u_proj", proj)
    scene.star_vao.render(moderngl.POINTS)
    ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)

    halo = scene.prog_halo
    set_mat(halo, "u_view", view)
    set_mat(halo, "u_proj", proj)
    halo["u_color"].value = (0.35, 0.16, 0.04)
    ctx.blend_func = (moderngl.ONE, moderngl.ONE)
    hm = billboard_model(sun_pos, SUN_GLOW, cam)
    set_mat(halo, "u_model", hm)
    scene.halo_vao.render(moderngl.TRIANGLES)
    ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
    ctx.depth_mask = True

    ctx.line_width = 2.0
    line = scene.prog_line
    set_mat(line, "u_view", view)
    set_mat(line, "u_proj", proj)
    scene.ring_vao.render(moderngl.LINE_LOOP)

    return scene.fbo.read(viewport=(0, 0, vw, vh), components=3)


def to_surface(data, w, h):
    import pygame
    return pygame.image.frombuffer(data, (w, h), "RGB").convert()
