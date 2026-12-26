"""Stadion Gelora Bandung Lautan Api. Outline and turn from OpenStreetMap relation 9084054, pitch 617613479, track 15016125.
No published height found. The 42 m side roofs, 38 m end rims and 31 m roof edge are estimates, measured from two drone
photos with the mapped pitch as the scale (about +-5 m). Shapes from the same photos:
https://www.antarafoto.com/id/view/1064900/stadion-gelora-bandung-lautan-api
https://www.antarafoto.com/id/view/981960/anggaran-perawatan-stadion-gbla-minim
https://colorbond.id/inspirations/gelora-bandung-lautan-api
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

SEAT, SAND, TRACK, PITCH, VERGE = PORCH_ROOF, STONE, ROOF, LAWN, ROOF_DARK
WHITE, PAVING = FLAT_ROOF, DOME      # the roof takes only the baked light


def oval(t, a, b, z, n=2.4):
    """A point on a rounded oval, a by b metres, at an angle in degrees from east towards north."""
    c, s = math.cos(math.radians(t)), math.sin(math.radians(t))
    r = (abs(c/a)**n + abs(s/b)**n)**(-1/n)
    return (r*c, r*s, z)


# One section from the outer foot to the pitch. The side roofs sweep to the ground, the ends stay open under a raised edge.
# The map draws the stadium as a 5 m block. Its tile ID also covers about 5,300 houses, so it cannot be hidden by ID:
# the podium, the roof foot and the front rows are all just outside or above that block.
BOWL = [(98, 128, 27), (85.5, 119, 21), (82.5, 117, 20.2), (66, 107, 14), (64, 105, 14), (64, 105, 10.8), (53, 96, 5.3),
        (53, 96, .6), (45.5, 87, .6, 3), (34.8, 53.2, .6, 60)]
SIDE = [(114.4, 151, 0, 4.6), (114.4, 151, 5.3, 4.6), (113.7, 150.5, 7.5, 4), (112.8, 150, 10, 3.7), (110, 148, 16, 3.4),
        (105.5, 144, 24, 3.3), (98, 138, 31, 3.2), (88, 131, 37, 3.2), (77, 124, 40.5, 4),
        (64, 115, 42, 8), (64, 115, 40.3, 8)] + BOWL
END = [(113.5, 152.2, 0, 2.8), (113.5, 152.2, 5.3, 2.8), (104, 136, 5.3), (104, 136, 24.5), (107, 140, 24.3),
       (109.5, 142.6, 26), (110, 143, 28.5), (108, 141, 31.2), (92, 126, 37),
       (80, 115, 38), (80, 115, 36.3)] + BOWL
SIDE_MATS = [WHITE]*3
END_MATS = [PAVING, PAVING, REVEAL]
MATS = [WHITE]*6 + [PLASTER, ROOF_DARK, SEAT, PLASTER, SEAT, PLASTER, PLASTER, SAND, PLASTER, VERGE, TRACK]
HALF, ARC = [6, 12, 18, 24, 30, 34.6, 41.5], [41.5, 44.5, 48, 52.5, 56.8, 61, 65, 69, 73, 77, 81.5, 86, 90]
SECTIONS = [s for o in (0, 180) for s in
            [(o-t, SIDE) for t in HALF[::-1]] + [(o+t, SIDE) for t in [0]+HALF] +
            [(o+t, END) for t in ARC] + [(o+180-t, END) for t in ARC[-2::-1]]]


def bowl():
    bm = bmesh.new()
    s = Shell(bm)
    rows = [[oval(t, *p) for p in cut] for t, cut in SECTIONS]
    for i in range(len(rows)):
        a, b = rows[i-1], rows[i]
        for k, mat in enumerate((SIDE_MATS if SECTIONS[i-1][1] is SECTIONS[i][1] is SIDE else END_MATS) + MATS):
            s.face([a[k], b[k], b[k+1], a[k+1]], mat)
    s.face([r[-1] for r in rows], PITCH)
    s.face([r[0] for r in rows[::-1]], VERGE)
    return bm


def bar(bm, a, b, r, mat):
    """A square bar between two points."""
    a, b = Vector(a), Vector(b)
    axis = (b-a).normalized()
    u = axis.cross(Vector((0, 0, 1) if abs(axis.z) < .95 else (1, 0, 0))).normalized()*r
    v = axis.cross(u)
    lo, hi = [[p+u+v, p-u+v, p-u-v, p+u-v] for p in (a, b)]
    s = Shell(bm)
    s.face(lo[::-1], mat); s.face(hi, mat)
    for i in range(4):
        s.face([lo[i-1], lo[i], hi[i], hi[i-1]], mat)


def solids():
    # The west stand's press boxes, standing on the seats.
    return [block(-72, -60, -26, 26, 0, 15.5, mat=PLASTER)]


def details():
    bm = bmesh.new()
    # Raked columns behind the open ends, up to the roof edge, and floor bands between them.
    for t, cut in SECTIONS:
        if cut is END and t % 180 not in (41.5, 138.5):
            bar(bm, oval(t, 109, 142, 5), oval(t, 105, 137, 25), .75, SILL)
    # Brackets carry the roof from the top row of seats.
    for t, cut in SECTIONS[::2]:
        k = SIDE.index((64, 115, 40.3, 8))
        inner, back = oval(t, *cut[k]), oval(t, *BOWL[0])
        tip = [q + (p-q)*.42 for p, q in zip(inner, back)]
        bar(bm, oval(t, 92, 123.7, 23.5), (*tip[:2], tip[2]), .55, SILL)
    # Leaning masts and wavy screens around the southern end only. Fewer, thicker bars than the real lattice, which would flicker.
    prev = None
    for i in range(27):
        t = 223 + i*94/26
        out = [oval(t, a, b, z) for a, b, z in [(109, 148, 5), (112.5, 150.2, 9), (113, 150.6, 15), (112, 149.4, 23), (109.7, 145.5, 35)]]
        for a, b in zip(out, out[1:]):
            bar(bm, a, b, .6, SILL)
        bar(bm, oval(t, 105, 141.5, 5), out[3], .5, SILL)
        if prev:
            for lo, hi in ((8.5, 14), (16, 21.5)):
                s = Shell(bm)
                e = [oval(t - 94/26*f, a, 150.6-(113-a), z + dz) for a in (112.9, 112.3)
                     for f, z, dz in ((1, lo, -1), (0, lo, 1), (0, hi, 1), (1, hi, -1))]
                for q in ((0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
                    s.face([e[j] for j in q], GLASS)
        prev = out
    # The scoreboard stands on the northern seats.
    for x in (-6, 6):
        box(bm, x-.8, x+.8, 117, 118.6, 14, 25, PLASTER)
    box(bm, -11, 11, 116.5, 118.6, 24, 34, PLASTER)
    box(bm, -9.5, 9.5, 116.2, 117, 25.5, 32.5, GLASS)
    # Glazed front of the press boxes.
    box(bm, -60.4, -59.6, -24, 24, 11, 14.5, GLASS)
    return bm


lib.configure('gbla', srgb={PLASTER: (176, 178, 178), WHITE: (178, 183, 186), PAVING: (122, 116, 107), SEAT: (72, 86, 103),
              SAND: (138, 131, 116), TRACK: (128, 101, 80), PITCH: (66, 90, 62), VERGE: (74, 76, 70), GLASS: (74, 88, 106),
              REVEAL: (58, 74, 94), SILL: (164, 173, 179)},
              density={PLASTER: .6, STONE: .6, ROOF: .5, ROOF_DARK: .3, LAWN: .4, DOME: .4, FLAT_ROOF: .8, PORCH_ROOF: .6})
lib.run(solids, None, bowl, details, shadow=(1, 7), outline=[oval(t, 114, 152, 0, 3)[:2] for t in range(0, 360, 10)],
        views={'front': (-35, 58, 760, (0, 0, 15)), 'behind': (150, 58, 760, (0, 0, 15)), 'low': (-20, 78, 760, (0, 0, 15)),
               'top': (0, 5, 760, (0, 0, 0)), 'close': (-20, 66, 330, (20, -90, 15))})
