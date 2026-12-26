"""Tegalega, 45 m including the plinth and flames.
https://www.detik.com/jabar/berita/d-8691593/8-landmark-bersejarah-bandung-yang-wajib-diketahui
https://hypeabis.id/assets/content/20210803152501_Bandung_Lautan_Api.jpg
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib


def solids():
    base = bmesh.new()
    cone(base, 0, 0, 0, 12, 6.6, 3.8, STONE, 9)
    return [base]


def details():
    bm = bmesh.new()
    for i in range(3):
        a = math.tau * i / 3
        x, y = 2.1 * math.cos(a), 2.1 * math.sin(a)
        cone(bm, x, y, 3.7, 1.36, 1.48, 23.7, PLASTER, 16)
        cone(bm, x, y, 3.8, 1.52, 1.52, .42, ROOF_DARK, 16)
    cone(bm, 0, 0, 0, 13, 13, .32, ROOF_DARK, 9)
    cone(bm, 0, 0, 3.7, 6.8, 6.8, .16, ROOF_DARK, 9)
    return bm


def flame(bm, a, profile, mat):
    # Oval cross sections twist and fold outwards into the wind.
    shell = Shell(bm)
    for j, (z, distance, bend, width) in enumerate(profile):
        x, y = distance * math.cos(a) - bend * math.sin(a), distance * math.sin(a) + bend * math.cos(a)
        b = a + .19 * j
        row = []
        for i in range(12):
            t = i * math.tau / 12
            u, v = width * math.cos(t), width * .62 * math.sin(t)
            row.append((x + u * math.cos(b) - v * math.sin(b), y + u * math.sin(b) + v * math.cos(b), z))
        if j:
            for i in range(12):
                shell.face([prev[i-1], prev[i], row[i], row[i-1]], mat)
        else:
            shell.face(row[::-1], mat)
        prev = row
    shell.face(row, mat)


def roofs():
    bm = bmesh.new()
    for i, top in enumerate([43, 45, 43.5]):
        a = math.tau * i / 3
        flame(bm, a, [(26.6, 2.1, 0, 1.4), (28, 2.1, 0, 1.7), (31, 2.5, .6, 2.1),
                      (34, 2, 1.6, 2.8), (37, 1, 1.3, 2.6), (39, 1, -.4, 2.2),
                      (top-1.8, 2.4, -1.4, 1.25), (top, 1.1, -2, .46)], ROOF)
        flame(bm, a, [(29, 2, 0, 1), (32, 3.2, -.4, 1.8), (34, 4.9, -.2, 2.05),
                      (36, 4.35, .8, 1.65), (37, 4.7, 1.8, 1.42), (38, 6.3, 2.1, 1),
                      (39.6-i*.6, 7.4, 1.2, .36)], PLASTER)
    return bm


lib.configure('lautan-api', srgb={STONE: (102, 97, 89), PLASTER: (157, 126, 74), ROOF: (194, 165, 99)})
lib.run(solids, None, roofs, details, shadow=(.6, 4),
        outline=[(13 * math.cos(i * math.tau/9), 13 * math.sin(i * math.tau/9)) for i in range(9)],
        views={'front': (-31, 68, 100, (0, 0, 22)), 'behind': (149, 55, 110, (0, 0, 20))})
