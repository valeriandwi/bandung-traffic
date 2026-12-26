"""Jembatan Pasupati. OpenStreetMap ways 416528156/7, x along the deck towards Dago.
Pylon 53 m, deck 17.71 m, 55 + 106 m spans and cable layout from the as-built study, fig. 1:
https://journal-itb.org/jts/volumes/2023/30/issues/3/evaluasi-kinerja-struktur-jembatan-kabel-pancang-pasupati-bandung.body.html
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

# The map draws flyover traffic at ground level. Keep only the structure above the deck.
PYLON = 53 - 17.71


def solids():
    bm = bmesh.new()
    cone(bm, 0, 0, 0, 1.4, 1.1, PYLON, PLASTER)
    return [bm]


def barriers():
    bm = bmesh.new()
    box(bm, -63, 106, -1, 1, 0, .9, STONE)
    for side in (-1, 1):
        y = side*16
        box(bm, -63, 106, y-.8, y+.8, 0, .4, STONE)
        box(bm, -63, 106, y-.5, y+.5, .4, 1.1, PLASTER)
        for x in range(-60, 106, 5):
            box(bm, x-.4, x+.4, y-.65, y+.65, 0, 1.2, REVEAL)
    return bm


def stay(bm, x, y, z, radius):
    # Enlarge the stays to hold a continuous pixel at zoom 16. Sleeves at both ends.
    a = math.atan2(z-.85, x)
    for start, end, r, mat in [(0, .07, radius+.15, REVEAL), (.06, .94, radius, SILL),
                               (.93, 1, radius+.25, GOLD)]:
        shell = Shell(bm)
        for t in (start, end):
            row = [(x*t + r*math.sin(a)*math.cos(i*math.pi/4), y + r*math.sin(i*math.pi/4),
                    z + (.85-z)*t + r*math.cos(a)*math.cos(i*math.pi/4)) for i in range(8)]
            if t == start:
                shell.face(row, mat)
                prev = row
            else:
                for i in range(8):
                    shell.face([prev[i-1], prev[i], row[i], row[i-1]], GLASS if mat == SILL and 3 <= i <= 6 else mat)
                shell.face(row[::-1], mat)


def details():
    bm = bmesh.new()
    cone(bm, 0, 0, 0, 1.5, 1.45, 4, ROOF)
    for side in (-1, 1):
        y = side
        box(bm, -1.6, 1.6, y-.45, y+.45, PYLON-20, PYLON, PORCH_ROOF)
        box(bm, -.6, .6, y-.5, y+.5, PYLON-20, PYLON-1, PLASTER)
        for i in range(5):
            stay(bm, -33-7*i, side*.6, PYLON-19+3.8*i, .57)
    for i in range(9):
        stay(bm, 18+10*i, 0, PYLON-17+1.65*i, .63)
    return bm


lib.configure('pasupati', center=(-21, 0), srgb={PLASTER: (214, 210, 200), STONE: (132, 138, 148),
              SILL: (211, 210, 202), GLASS: (161, 161, 157), ROOF: (68, 99, 129), PORCH_ROOF: (153, 104, 129)})
lib.run(solids, None, barriers, details, outline=[(-2, -1), (2, -1), (2, 1), (-2, 1)], shadow=(.5, .5),
        views={'front': (16, 64, 300, (0, 0, 22)), 'behind': (157, 55, 310, (0, 0, 22))})
