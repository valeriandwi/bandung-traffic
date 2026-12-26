"""Masjid Raya Bandung. The arcade faces east across Alun-Alun.
OpenStreetMap ways 157838266, 397454875–6 and 1594705557. Photo references:
https://commons.wikimedia.org/wiki/Category:Grand_Mosque_of_Bandung
Minarets, 81 m including the spire:
https://simbi.kemenag.go.id/en/artikel/menengok-sejarah-masjid-raya-bandung-provinsi-jawa-barat
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

HALL = (-68, 1, -14.5, 33.5)
ARCADE = (-1, 35.5, -35, 72.5)
GATE = (29, 39, 5, 33)
TOWERS = [(25, 64.2), (25.5, -26.5)]


def solids():
    parts = []
    for bounds, h in [(HALL, 13), (ARCADE, 10), (GATE, 15)]:
        x0, x1, y0, y1 = bounds
        parts.extend([block(*bounds, 0, h), cornice(*bounds, h - .6, .9, .65),
                      cornice(*bounds, 7.4, .45),
                      block(x0 - .3, x1 + .3, y0 - .3, y1 + .3, 0, .75, mat=STONE)])
    for y in (5, 33):
        parts.append(block(38, 39.7, y - .7, y + .7, .6, 14.5))
    for i in range(3):
        parts.append(block(38, 44 - i * 1.4, 6, 32, 0, .3 * (i + 1), mat=STONE))
    return parts


def specs():
    # Five tall arches at the central entrance, lower arcades to either side.
    for i in range(5):
        yield 'x', 39, 1, 10 + i * 4.5, 3.4, .9, 7.2, True
    for a, b in [(-34, 4), (34, 72)]:
        for y in bays(a, b, 5.5):
            yield 'x', 35.5, 1, y, 4.1, .9, 5.8, True
    for y, sign in [(-35, -1), (72.5, 1)]:
        for x in bays(0, 34, 5.5):
            yield 'y', y, sign, x, 4.1, .9, 5.8, True
    for a, b in [(-34, -15), (34, 72)]:
        for y in bays(a, b, 5.5):
            yield 'x', -1, -1, y, 3.6, 1, 5.8, True
    for axis, wall, sign, a, b in [('x', -68, -1, -13, 32),
                                    ('y', -14.5, -1, -67, -2), ('y', 33.5, 1, -67, -2)]:
        for u in bays(a, b, 5.5):
            for z in (1.2, 7.95):
                yield axis, wall, sign, u, 3, z, 4.3, True


def revolve(bm, x, y, profile, n):
    """One continuous shell, so projecting balconies don't hide the shaft below them."""
    shell = Shell(bm)
    for j, (z, r, mat) in enumerate(profile):
        ring = [(x + r * math.cos(i * math.tau / n), y + r * math.sin(i * math.tau / n), z) for i in range(n)]
        if j:
            for i in range(n):
                shell.face([prev[i - 1], prev[i], ring[i], ring[i - 1]], mat)
        else:
            shell.face(ring[::-1], mat)
        prev = ring
    shell.face(ring, mat)


def roofs():
    bm = bmesh.new()
    for x, y, z, r in [(-30, 10, 13, 15), (19, -8, 10, 9), (19, 46, 10, 9)]:
        base = z + 3.5
        profile = [(z, r + .6, PLASTER), (base - .7, r + .6, PLASTER), (base, r + 1, STONE)]
        for j in range(10):
            a = math.pi * j / 18
            profile.append((base + r * .9 * math.sin(a), r * math.cos(a), DOME))
        revolve(bm, x, y, profile, 32)
        cone(bm, x, y, base + r * .9 - .1, .52, .08, 3.2, GOLD)
    for x, y in TOWERS:
        for z, r in [(74, 7.6), (75.2, 6.1)]:
            hip(bm, x - r, x + r, y - r, y + r, z, 3.6, r, over=0, mat=ROOF_DARK)
        cone(bm, x, y, 78.5, .45, .06, 2.5, GOLD)
    return bm


def details():
    bm = bmesh.new()
    for x, y in TOWERS:
        # Solid octagonal shafts stay several pixels wide even at zoom 16.
        revolve(bm, x, y, [
            (10, 7, PLASTER), (16, 4.4, PLASTER),
            (30, 4.4, PLASTER), (32.7, 5.7, PLASTER), (34, 5.7, STONE), (34, 4.2, STONE),
            (48, 4.2, PLASTER), (50.7, 5.7, PLASTER), (52, 5.7, STONE), (52, 4, STONE),
            (64, 4, PLASTER), (68.5, 7, PLASTER), (70, 7, STONE), (72, 7, GLASS),
            (73.7, 7.7, STONE)], 8)
    # Flat turf above the map, inset from the two small buildings along the plaza.
    box(bm, 45, 113, -6, 46, 0, .24, LAWN)
    return bm


lib.configure('masjid-raya', srgb={PLASTER: (217, 208, 188), FLAT_ROOF: (217, 208, 188), DOME: (155, 156, 150),
                                  STONE: (151, 136, 112), ROOF_DARK: (58, 61, 62)},
              density={PLASTER: 1, STONE: .7, DOME: 1.1, LAWN: .5}, recess=.8)
lib.run(solids, specs, roofs, details,
        outline=[(-68, -14.5), (-1, -14.5), (-1, -35), (35.5, -35), (35.5, 5),
                 (39, 5), (39, 33), (35.5, 33), (35.5, 72.5), (-1, 72.5), (-1, 33.5),
                 (-68, 33.5)], shadow=(.6, 5),
        views={'front': (-78, 68, 340, (12, 19, 31)), 'behind': (108, 55, 360, (12, 19, 28))})
