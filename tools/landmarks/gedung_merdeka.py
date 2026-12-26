"""Gedung Merdeka and the Asia-Afrika museum, facing south on Jl. Asia Afrika.
OpenStreetMap ways 166968557–9, rounded out past the grey tiles. Photos for shape only:
https://commons.wikimedia.org/wiki/Category:Gedung_Merdeka
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

# West hall, set-back rear gallery and the museum up Jl. Braga.
WINGS = [(-25.5, 28, -24.5, 28, 9), (-5.5, 13, 26, 54, 8),
         (11, 38, 41, 54, 8), (37.5, 70.5, 3, 35, 10)]
FRONT = (-10, 18, -26, -16)
PORTAL = (-4, 12, -28, -22)


def curve(over=0):
    return [(51 + (19 + over) * math.cos(i * math.pi / 32),
             -6 + (19 + over) * math.sin(i * math.pi / 32)) for i in range(-16, 1)]


def museum():
    bm = bmesh.new()
    shell = Shell(bm)
    for z, over, mat in [(0, 0, STONE), (1, 0, STONE), (4, 0, GLASS), (4, 1, PLASTER),
                         (4.6, 1, PLASTER), (4.6, .2, PLASTER), (11, .2, PLASTER)]:
        edge = [(27, -25 - over), (33, -27 - over), (40, -25 - over), *curve(over),
                (70 + over, 7), (49, 7), (49, -3), (27, -3)]
        row = [(*p, z) for p in edge]
        if z == 0:
            shell.face(row[::-1], mat)
        else:
            for i in range(len(row)):
                shell.face([prev[i - 1], prev[i], row[i], row[i - 1]], mat if i < len(row) - 3 else PLASTER)
        prev = row
    shell.face(row, PLASTER)
    return bm


def solids():
    parts = []
    for x0, x1, y0, y1, h in WINGS + [(*FRONT, 14), (*PORTAL, 15)]:
        parts.extend([block(x0, x1, y0, y1, 0, h),
                      block(x0 - .2, x1 + .2, y0 - .2, y1 + .2, 0, 1, mat=STONE),
                      cornice(x0, x1, y0, y1, h - 1.5, .8)])
    parts.extend([museum(), block(68, 73, 6.5, 18.5, 0, 9.8)])
    # The colonnade supports the continuous white wall around the corner.
    piers = bmesh.new()
    for x, y in [(33, -27), (39, -25.4), (43, -25), (47, -25), *curve(.2)[::2], (70, -2), (70, 2)]:
        cone(piers, x, y, 0, .5, .5, 4.2, PLASTER)
    parts.append(piers)
    # Stepped parapet, entrance canopy and four projecting piers.
    parts.extend([cornice(*FRONT, 10.5, .55), cornice(*PORTAL, 11, .65),
                  block(-5, 13, -31.5, -27, 5.1, 5.8),
                  block(-25, -10, -25, -24, 3.9, 4.4)])
    for x in (-3, 1.67, 6.33, 11):
        parts.extend([block(x - .65, x + .65, -28.8, -27.6, 0, 11),
                      block(x - .8, x + .8, -29, -27.7, 0, 1.5, mat=STONE)])
    return parts


def specs():
    for x in (-.67, 4, 8.67):
        yield 'y', -28, -1, x, 3, .55, 4.4, False
        yield 'y', -28, -1, x, 2.8, 7.3, 3, False
    for x in (-8.4, -5.8, 13.8, 16.4):
        for z in (1.6, 7.3):
            yield 'y', -26, -1, x, 1.6, z, 3, False
    for axis, wall, sign, a, b in [
        ('y', -24.5, -1, -25, -10), ('y', -24.5, -1, 18, 26),
        ('x', -25.5, -1, -23, 27), ('y', 28, 1, -25, -6), ('y', 28, 1, 14, 27),
        ('x', 28, 1, -2, 27), ('x', -5.5, -1, 29, 53), ('y', 54, 1, -5, 37),
        ('y', 41, -1, 14, 37), ('y', 35, 1, 39, 69), ('x', 37.5, -1, 4, 34),
        ('x', 70.5, 1, 20, 34)]:
        for u in bays(a, b, 4.8):
            if wall == -24.5 and u < -10:
                yield axis, wall, sign, u, 3, 1.4, 2.5, False
                yield axis, wall, sign, u, 3, 4.4, 1.9, False
            else:
                yield axis, wall, sign, u, 2.8, 1.4, 4.5, False


def roofs():
    bm = bmesh.new()
    hip(bm, -24, 27, -17, 27, 9, 6.2, 15, over=.4)
    hip(bm, -5, 37, 42, 53, 8, 2.6, 6, over=.5)
    hip(bm, 38.5, 69, 7, 34, 10, 3.8, 11, over=.4)
    return bm


def details():
    bm = bmesh.new()
    for x in (-2, 10):
        cone(bm, x, -28.2, 14.7, .15, .1, 6, STONE)
    for x in (-3, 1.67, 6.33, 11):
        cone(bm, x, -29, 5.8, .38, .58, 1.5, GOLD)
    for x in [-23, -19, -15, -11, *range(21, 52, 4)]:
        cone(bm, x, -29.4, 0, .19, .14, 10.8, STONE, 6)
    return bm


lib.configure('gedung-merdeka', srgb={PLASTER: (220, 217, 208), STONE: (100, 98, 94), FLAT_ROOF: (138, 135, 129)})
lib.run(solids, specs, roofs, details,
        outline=[(-25, -24), (-5, -26), (-4, -29), (12, -29), (13, -26), (51, -25),
                 (60, -23), (67, -16), (70, -7), (70, 35), (37.5, 35), (37.5, 3), (49, 3),
                 (49, -3), (28, -3), (28, 28), (13, 28), (13, 41), (38, 41), (38, 54),
                 (-5, 54), (-5, 28), (-25, 28)], shadow=(.7, 3),
        views={'front': (-20, 66, 195, (22, 0, 6)), 'behind': (160, 50, 230, (22, 12, 6))})
