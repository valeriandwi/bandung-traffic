"""Five split bamboo forms, tallest 17 m above the plaza.
https://museum.kemenbud.go.id/museum/profile/monumen%2Bperjuangan%2Brakyat%2Bjawa%2Bbarat
Plan reference https://ik.imagekit.io/tvlk/blog/2025/05/shutterstock_2247984807.jpg
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

N = 64


def arc(bm, x, y, radius, width, start, end, z, heights, mat, count=24):
    """A curved wall with a sloping crown, laid out in degrees."""
    shell = Shell(bm)
    for i in range(count + 1):
        t = i / count
        a = math.radians(start + (end - start) * t)
        top = heights[0] + (heights[1] - heights[0]) * t
        row = [(x + r * math.cos(a), y + r * math.sin(a), h)
               for r, h in [(radius, z), (radius + width, z), (radius + width, top), (radius, top)]]
        if i:
            for k in range(4):
                shell.face([prev[k-1], prev[k], row[k], row[k-1]], mat)
        else:
            shell.face(row[::-1], mat)
        prev = row
    shell.face(row, mat)


def solids():
    bm = bmesh.new()
    cone(bm, 0, 0, 0, 34, 34, .5, STONE, N)
    # Keep the museum wall in the masonry, below its overhanging stepped roof.
    wall = bmesh.new()
    arc(wall, 0, 0, 18.8, 14.9, -15, 195, .4, (5.4, 5.4), STONE, 48)
    return [bm, wall]


def roofs():
    bm = bmesh.new()
    for i in range(5):
        arc(bm, 0, 0, 20 + i*2.4, 13.8 - i*2.4, -13, 193, 5.2 + .32*i,
            (5.62 + .32*i,)*2, FLAT_ROOF, 48)
    return bm


def details():
    bm = bmesh.new()
    for i in range(6):
        cone(bm, 0, 0, .45 + i*.4, 33 - 1.7*i, 33 - 1.7*i, .45, FLAT_ROOF, N)
    cone(bm, 0, 0, 2.86, 22.5, 22.5, .14, ROOF_DARK, N)
    # Nested crescents, the rear wall facing the avenue, the side walls opening outwards.
    for i in range(4):
        arc(bm, 0, 8, 4 + 1.55*i, 1.5, 16, 164, 2.95, (18.5 + .5*i,)*2, PLASTER)
    for side in (-1, 1):
        for i in range(3):
            h = 18 - i*1.3
            a = 0 if side < 0 else 180
            arc(bm, 14*side, 3, 3.5 + i*1.55, 1.5, a-68, a+68, 2.95,
                (h-5, h) if side < 0 else (h, h-5), PLASTER)
            a = 218 if side < 0 else 322
            arc(bm, side*5, -5, 8 + i*1.55, 1.5, a-39, a+39, 2.95,
                (14-i, 5) if side < 0 else (5, 14-i), PLASTER)
    # Bronze Garuda on the central wall.
    ball(bm, 0, 4, 13.5, .95, GOLD)
    for side in (-1, 1):
        wing = Shell(bm)
        pts = [(0, 13.8), (side*3.1, 15.8), (side*2.6, 14), (0, 12.6)]
        for y in (3.4, 4.4):
            wing.face([(x, y, z) for x, z in pts], GOLD)
        for j in range(4):
            wing.face([(x, y, z) for (x, z), y in [(pts[j-1], 3.4), (pts[j], 3.4),
                                                    (pts[j], 4.4), (pts[j-1], 4.4)]], GOLD)
    return bm


lib.configure('monju', srgb={PLASTER: (202, 202, 196), FLAT_ROOF: (156, 150, 141),
                             ROOF_DARK: (79, 79, 83), STONE: (133, 126, 115)})
lib.run(solids, None, roofs, details, shadow=(.5, 5),
        outline=[(34*math.cos(i*math.tau/N), 34*math.sin(i*math.tau/N)) for i in range(N)],
        views={'front': (14, 63, 120, (0, 0, 8)), 'behind': (195, 55, 140, (0, 0, 8))})
