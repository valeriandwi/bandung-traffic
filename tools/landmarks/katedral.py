"""St Peter's, Bandung. 13 m walls, 26 m tower, estimated 45 m to the cross from façade proportions.
https://repository.maranatha.edu/737/7/Semnas%20Peran%20Ars%20Perkotaan%20dlm%20Mewujudkan%20Kota%20Tropis.pdf#page=6
https://registrasi.katedralbandung.org/katedral_header.jpg
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

TOWER = (-30, -18, 3, 13.6)


def solids():
    parts = []
    for bounds, h in [((-29, 23, -7, 9), 13), ((4, 16, -13, 14), 13),
                      ((-27, 23, -10.5, -5), 6), ((-20, 12, 8, 13.5), 6),
                      ((21, 28, -4, 8.8), 10), (TOWER, 26)]:
        parts.extend([block(*bounds, 0, h), cornice(*bounds, h-.45, .48),
                      cornice(*bounds, 2.4, .32, .36), block(*bounds, 0, 1, mat=STONE)])
    parts.append(cornice(*TOWER, 12, .5, .65))
    for x in (-29.6, -18.4):
        for y in (3.4, 13.2):
            parts.extend([block(x-.95, x+.95, y-.95, y+.95, 0, 16),
                          block(x-.68, x+.68, y-.68, y+.68, 15, 22)])
    for y in (-7, 2.6):
        parts.append(block(-29.65, -25, y-.65, y+.65, 0, 14))
    for x in range(-20, 5, 4):
        for y in (-10.5, 13.5):
            parts.append(block(x-.5, x+.5, y-1, y+1, 0, 5.8))
    return parts


def specs():
    for x in range(-14, 4, 4):
        for y, sign in [(-7, -1), (9, 1)]:
            yield 'y', y, sign, x, 2.45, 6.65, 5.35, 'pointed'
    for wall, sign in [(-13, -1), (14, 1)]:
        yield 'y', wall, sign, 10, 6, 2.9, 9.6, 'pointed'
    yield 'x', -29, -1, -2, 4.5, .4, 4, False
    yield 'x', -29, -1, -2, 5.6, 5, 7.2, 'pointed'  # keep the arch below the cornice so the cut retains its glass
    for axis, wall, sign, center in [('x', -30, -1, 8.3), ('x', -18, 1, 8.3),
                                     ('y', 13.6, 1, -24), ('y', 3, -1, -24)]:
        yield axis, wall, sign, center, 3.35, 14, 10.5, 'pointed'
        if (axis, sign) in [("y", 1), ("x", -1)]:
            yield axis, wall, sign, center, 2.7, 4, 7, 'pointed'
    for y in (-1, 3):
        yield 'x', 28, 1, y, 2.4, 2, 7, 'pointed'


def gable(bm, x0, x1, y, width, rise, across=False):
    shell = Shell(bm)
    def end(x):
        return [(v, x, h) if across else (x, v, h)
                for v, h in [(y-width, 12.9), (y+width, 12.9), (y, 13+rise)]]
    a, b = end(x0), end(x1)
    shell.face(a, PLASTER)
    shell.face(b[::-1], PLASTER)
    for i in range(3):
        shell.face([a[i-1], b[i-1], b[i], a[i]], ROOF)


def roofs():
    bm = bmesh.new()
    gable(bm, -29.15, 23.1, 1, 8.4, 9)
    gable(bm, -13.2, 14.2, 10, 6.4, 8, True)
    hip(bm, 20, 28, -4, 8.8, 10, 4, 4, over=.5)
    hip(bm, *TOWER, 26, 17, 6, over=.38, mat=ROOF_DARK)
    for bounds in [(-27, 23, -10.5, -5), (-20, 12, 8, 13.5)]:
        hip(bm, *bounds, 6, 1.7, 3, over=.45)
    return bm


def details():
    bm = bmesh.new()
    # Tall lancets with a round tracery panel over the centre lights.
    for axis, wall, center, sign in [('x', -29, -2, -1), ('y', -13, 10, -1), ('y', 14, 10, 1)]:
        for u in (center-1, center+1):
            a, b = (wall, u) if axis == 'x' else (u, wall)
            dx, dy = (.62, .21) if axis == 'x' else (.21, .62)
            box(bm, a-dx, a+dx, b-dy, b+dy, 5 if axis == 'x' else 2.9, 10.4)
        shell = Shell(bm)
        def ring(r, depth):
            pts = []
            for i in range(24):
                t = i*math.tau/24
                u, v, z = center+r*math.cos(t), wall+sign*depth, 10.6+r*math.sin(t)
                pts.append((v, u, z) if axis == 'x' else (u, v, z))
            return pts
        outer, inner, back = ring(2.15, .75), ring(1.57, .75), ring(2.15, -.15)
        for i in range(24):
            shell.face([outer[i-1], outer[i], inner[i], inner[i-1]], PLASTER)
            shell.face([back[i-1], back[i], outer[i], outer[i-1]], STONE)
        shell.face(inner, GLASS)
        for j in range(6):
            t = j * math.pi / 3
            u, v, z = center + math.cos(t)*.97, wall + sign*.75, 10.6 + math.sin(t)*.97
            a, b = (v, u) if axis == 'x' else (u, v)
            ball(bm, a, b, z, .34, STONE, 6, 3)
        shell.face(back[::-1], PLASTER)
    for x,y in [(-30,8.3), (-18,8.3), (-24,13.6), (-24,3)]:
        box(bm, x-.24, x+.24, y-.24, y+.24, 14, 24.45)
    box(bm, -24.46, -23.54, 7.84, 8.76, 41, 45, GOLD)
    box(bm, -24.38, -23.62, 6.9, 9.7, 43.1, 43.7, GOLD)
    return bm


lib.configure('katedral', srgb={PLASTER: (212, 208, 199), ROOF: (70, 68, 71), ROOF_DARK: (60, 64, 76),
                               FLAT_ROOF: (166, 163, 155)}, recess=.72)
lib.run(solids, specs, roofs, details, shadow=(.5, 4),
        outline=[(-29,-7), (-27,-7), (-27,-10.5), (4,-10.5), (4,-13), (16,-13), (16,-10.5),
                 (23,-10.5), (23,-4), (28,-4), (28,8.8), (23,8.8), (23,9), (16,9), (16,14),
                 (-30,14), (-30,3), (-29,3)],
        views={'front': (63, 62, 122, (0, 0, 15)), 'behind': (-117, 55, 135, (0, 0, 15))})
