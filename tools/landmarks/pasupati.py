"""Jembatan Pasupati. OpenStreetMap ways 416528156/7, x along the deck towards Dago.
Pylon 53 m, deck 17.71 m, 55 + 106 m spans and cable layout from the as-built study, fig. 1:
https://journal-itb.org/jts/volumes/2023/30/issues/3/evaluasi-kinerja-struktur-jembatan-kabel-pancang-pasupati-bandung.body.html
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

DECK = 17.71


def solids():
    bm = bmesh.new()
    cone(bm, 0, 0, 0, 5, 3.5, DECK, STONE)
    cone(bm, 0, 0, DECK, 3.5, 2.8, 53-DECK, PLASTER)
    for x in (-55, 106):
        box(bm, x-2, x+2, -3, 3, 0, DECK-2, STONE)
    return [bm]


def girders():
    bm = bmesh.new()
    # Only the median and parapets. Traffic is drawn at ground level between them.
    box(bm, -63, 106, -1.4, 1.4, DECK-2, DECK+.5, STONE)
    for side in (-1, 1):
        y = side*15.4
        box(bm, -63, 106, y-.65, y+.65, DECK-1.5, DECK, STONE)
        box(bm, -63, 106, y-.45, y+.45, DECK, DECK+1, PLASTER)
        for x in range(-60, 106, 5):
            box(bm, x-.4, x+.4, y-.7, y+.7, DECK-1.6, DECK+.9, REVEAL)
    for x in (-55, 106):
        box(bm, x-2.5, x+2.5, -15.5, 15.5, DECK-3, DECK-.5, STONE)
    return bm


def stay(bm, x, y, z, radius):
    # Enlarge the stays to hold a continuous pixel at zoom 16. Sleeves at both ends.
    a = math.atan2(z-DECK, x)
    for start, end, r, mat in [(0, .07, radius+.15, REVEAL), (.06, .94, radius, SILL),
                               (.93, 1, radius+.25, GOLD)]:
        shell = Shell(bm)
        for t in (start, end):
            row = [(x*t + r*math.sin(a)*math.cos(i*math.pi/4), y + r*math.sin(i*math.pi/4),
                    z + (DECK-z)*t + r*math.cos(a)*math.cos(i*math.pi/4)) for i in range(8)]
            if t == start:
                shell.face(row, mat)
                prev = row
            else:
                for i in range(8):
                    shell.face([prev[i-1], prev[i], row[i], row[i-1]], GLASS if mat == SILL and 3 <= i <= 6 else mat)
                shell.face(row[::-1], mat)


def details():
    bm = bmesh.new()
    cone(bm, 0, 0, DECK, 3.7, 3.6, 4, ROOF)
    for side in (-1, 1):
        y = 2.5*side
        box(bm, -2, 2, y-.5, y+.5, 33, 53, PORCH_ROOF)
        box(bm, -.7, .7, y-.6, y+.6, 33, 52, PLASTER)
        for i in range(5):
            stay(bm, -33-7*i, side*.72, 34+3.8*i, .57)
    for i in range(9):
        stay(bm, 18+10*i, 0, 36+1.65*i, .63)
    return bm


lib.configure('pasupati', center=(-21, 0), srgb={PLASTER: (214, 210, 200), STONE: (132, 138, 148),
              SILL: (211, 210, 202), GLASS: (161, 161, 157), ROOF: (68, 99, 129), PORCH_ROOF: (153, 104, 129)})
lib.run(solids, None, girders, details, outline=[(-4, -4), (4, -4), (4, 4), (-4, 4)], shadow=(1, 2),
        views={'front': (16, 64, 300, (0, 0, 22)), 'behind': (157, 55, 310, (0, 0, 22))})
