"""Small perspective-projected hardware models rendered into a Cairo surface."""
from math import cos, sin, tau

import cairo


def color(value):
    return tuple(int(value[index:index + 2], 16) / 255 for index in (0, 2, 4))


ICE = color("8FE6FF")
AMBER = color("FFD08C")
STEEL = color("344C68")
SHELL = color("243750")
BOARD = color("263E59")
RECESS = color("0D1828")
INK = color("102033")


def mix(first, second, blend):
    return tuple(a * (1 - blend) + b * blend for a, b in zip(first, second))


def path(context, points):
    context.move_to(*points[0])
    for point in points[1:]:
        context.line_to(*point)
    context.close_path()


class Scene:
    """Collect faces in model space and paint them from back to front."""

    def __init__(self):
        self.faces = []

    def face(self, points, tint, layer):
        self.faces.append((tuple(points), tint, layer))

    def plate(self, outline, top, depth, tint):
        front = [(x, y, top) for x, y in outline]
        back = [(x, y, top - depth) for x, y in outline]
        self.face(back, mix(tint, RECESS, 0.67), top)
        for index, point in enumerate(front):
            other = (index + 1) % len(front)
            shading = 0.36 if (front[other][0] - point[0]) < 0 else 0.58
            self.face([point, front[other], back[other], back[index]], mix(tint, RECESS, shading), top)
        self.face(front, tint, top)

    def block(self, x, y, width, height, top, depth, tint, bevel=0):
        a, b = width / 2, height / 2
        corner = min(bevel, a, b)
        outline = (
            (x - a + corner, y - b), (x + a - corner, y - b),
            (x + a, y - b + corner), (x + a, y + b - corner),
            (x + a - corner, y + b), (x - a + corner, y + b),
            (x - a, y + b - corner), (x - a, y - b + corner),
        ) if corner else ((x - a, y - b), (x + a, y - b), (x + a, y + b), (x - a, y + b))
        self.plate(outline, top, depth, tint)

    def disc(self, radius, top, depth, tint, center=(0, 0), steps=26):
        x, y = center
        self.plate([(x + radius * cos(tau * index / steps), y + radius * sin(tau * index / steps))
                    for index in range(steps)], top, depth, tint)

    def draw(self, context, origin, scale, pitch, yaw, roll=0):
        cx, cy = origin
        cp, sp = cos(pitch), sin(pitch)
        cyaw, syaw = cos(yaw), sin(yaw)
        cr, sr = cos(roll), sin(roll)
        vertices = {}

        def project(point):
            if point not in vertices:
                x, y, z = point
                x, z = x * cyaw + z * syaw, z * cyaw - x * syaw
                y, z = y * cp - z * sp, z * cp + y * sp
                xx, yy = x * cr - y * sr, x * sr + y * cr
                magnification = scale * 9 / (9 - z)
                vertices[point] = cx + xx * magnification, cy + yy * magnification, z
            return vertices[point]

        surfaces = []
        for points, tint, layer in self.faces:
            projected = [project(point) for point in points]
            depth = sum(point[2] for point in projected) / len(projected)
            surfaces.append(((layer, depth), [(point[0], point[1]) for point in projected], tint))
        for _, points, tint in sorted(surfaces, key=lambda surface: surface[0]):
            path(context, points)
            context.set_source_rgb(*tint)
            context.fill()


def backdrop(context, width, height, accent, energy):
    radius = min(11, width / 2, height / 2)
    for x, y, turn in ((width - radius, radius, -.25), (width - radius, height - radius, 0),
                       (radius, height - radius, .25), (radius, radius, .5)):
        context.arc(x, y, radius, turn * tau, (turn + .25) * tau)
    context.close_path()
    context.clip()
    gradient = cairo.LinearGradient(0, 0, width, height)
    gradient.add_color_stop_rgb(0, 0.068, 0.112, 0.178)
    gradient.add_color_stop_rgb(1, 0.042, 0.071, 0.117)
    context.set_source(gradient)
    context.paint()
    glow = cairo.RadialGradient(width * .52, height * .52, 0,
                                width * .52, height * .52, max(width * .52, height * .68))
    glow.add_color_stop_rgba(0, *accent, .10 + .08 * energy)
    glow.add_color_stop_rgba(1, *accent, 0)
    context.set_source(glow)
    context.paint()
    context.set_line_width(1)
    context.set_source_rgba(.35, .50, .65, .10)
    for x in range(14, width, 18):
        context.move_to(x + .5, 0)
        context.line_to(x + .5, height)
    for y in range(14, height, 18):
        context.move_to(0, y + .5)
        context.line_to(width, y + .5)
    context.stroke()


def gpu_rate(load, awake):
    return .34 + .47 * min(load / 100, 1) if awake and load is not None and load >= 1 else 0


def fan_rate(rpm):
    """Use a legible animation rate. RPM labels retain the actual readings."""
    return min(rpm, 6500) * .00095 + .75 if rpm is not None and rpm > 0 else 0


def gpu_model(accent, awake, energy):
    stage = Scene()
    stage.block(0, 0, 5.28, 2.63, .06, .19, BOARD, .18)
    stage.block(0, -.03, 5.06, 2.36, .12, .055, SHELL, .12)
    stage.block(0, 1.15, 4.36, .10, .14, .02, mix(STEEL, accent, .3), .03)
    stage.block(-.2, 1.41, 2.55, .28, .06, .15, color("8A602B"), .02)
    for index in range(17):
        stage.block(-1.35 + index * .14, 1.46, .065, .20, .074, .015, color("CFAB62"))
    for x in (-2.28, 2.28):
        for y in (-.94, .94):
            stage.disc(.105, .162, .042, STEEL, (x, y), 12)
            stage.block(x, y, .106, .025, .171, .006, RECESS)
    for x in (-1.68, 1.68):
        for y in (-.63, 0, .63):
            stage.block(x, y, .64, .38, .26, .13, INK, .06)
            stage.block(x, y, .43, .05, .27, .01, STEEL)
            trace_start = -1.17 if x < 0 else 1.17
            stage.block(trace_start, y, .50, .022, .148, .01, mix(STEEL, accent, .34))
    stage.block(0, 0, 1.82, 1.82, .25, .12, STEEL, .11)
    stage.block(0, 0, 1.60, 1.60, .38, .13, INK, .10)
    edge = mix(STEEL, accent, (.45 + energy * .54) if awake else .10)
    stage.block(0, 0, 1.29, 1.29, .42, .04, edge, .08)
    stage.block(0, 0, 1.12, 1.12, .47, .05, mix(RECESS, accent, .19 + energy * .22), .05)
    for row in range(5):
        for col in range(5):
            alpha = .14 + energy * (.25 + (row + col) % 3 * .13)
            stage.block((col - 2) * .166, (row - 2) * .166, .095, .095,
                        .48, .008, mix(SHELL, accent, alpha), .012)
    return stage


def fan_model(accent, phase, moving):
    stage = Scene()
    stage.block(0, 0, 2.28, 2.28, .08, .32, SHELL, .25)
    stage.block(0, 0, 2.18, 2.18, .13, .051, STEEL, .24)
    stage.disc(1.006, .144, .024, mix(SHELL, accent, .34 if moving else .18))
    stage.disc(.942, .157, .024, RECESS)
    for x in (-.88, .88):
        for y in (-.88, .88):
            stage.disc(.095, .153, .025, INK, (x, y), 12)
            stage.disc(.052, .17, .023, color("7B8EA7"), (x, y), 12)
    blade = ((.23, -.06), (.43, -.18), (.65, -.29), (.84, -.29),
             (.87, -.08), (.80, .13), (.62, .19), (.39, .14), (.24, .08))
    for index in range(7):
        angle = phase + tau * index / 7
        c, s = cos(angle), sin(angle)
        contour = [(x * c - y * s, x * s + y * c) for x, y in blade]
        stage.plate(contour, .235, .061, mix(STEEL, accent, .32))
    stage.disc(.248, .333, .127, SHELL)
    stage.disc(.186, .366, .039, mix(STEEL, accent, .37))
    stage.disc(.070, .382, .016, mix(RECESS, accent, .62 if moving else .27))
    return stage


def draw_gpu(context, width, height, load, phase, awake, accent=ICE):
    energy = min(max(load or 0, 0), 100) / 100 if awake else 0
    context.save()
    backdrop(context, width, height, accent, energy)
    pulse = sin(phase) * (.027 + energy * .035) if gpu_rate(load, awake) else 0
    scale = min(width / 7.2, height / 4.75)
    scene = gpu_model(accent, awake, max(0, min(1, energy + pulse)))
    scene.draw(context, (width * .51, height * .51), scale, .67 + pulse, -.47 + pulse, -.15)
    context.restore()


def draw_fan(context, width, height, rpm, phase, accent=AMBER):
    energy = min(max(rpm or 0, 0), 6500) / 6500
    context.save()
    backdrop(context, width, height, accent, energy)
    scale = min(width, height) / 3.23
    model = fan_model(accent, phase, fan_rate(rpm) > 0)
    model.draw(context, (width * .5, height * .54), scale, .49, -.34, -.18)
    context.restore()
