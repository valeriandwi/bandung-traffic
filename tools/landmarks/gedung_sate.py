"""Gedung Sate -> site/dist/gedung-sate.<hash>.glb  (see lib.py for how to run it and what it shares).

Shape: OpenStreetMap footprint (way 634270768: a 111 x 40 m bar and a 39 x 35 m rear stem, heading -1 deg,
origin = the landmark's `at` in site/dist/landmarks.js) and public photographs as reference only.
The building front faces north (+y).
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

# ---------------------------------------------------------------- the building
# The footprint from OpenStreetMap, relative to the landmark point, grown by GROW and moved by CENTER_X (the digitised
# outline is a little skewed and sits 0.55 m west of the landmark point). The map still draws its own grey block for the
# building; with the walls this far out, window recesses (RECESS deep) stay in front of it and nothing shows through.
GROW, RECESS, CENTER_X = 1.1, .4, -.55   # (RECESS and CENTER_X are given to configure below)
BAR_X, BAR_Y0, BAR_Y1 = 55.5 + GROW, -19.4 - GROW, 20.2 + GROW
STEM_X, STEM_Y0 = 19.5 + GROW, -54.0 - GROW
EAVE, PAV, BLOCK = 12.4, 13.9, 21.0            # wall heights: wings, end pavilions, central block
SHAFT = BLOCK + 5.6                            # top of the tower shaft
LANT = SHAFT + 4.7                             # top of the lantern, where the first dark roof starts
TY = 2.8                                       # tower axis (y); x = 0


def solids():
    """The masonry as overlapping boxes; the exact boolean unions them and removes what is inside."""
    parts = []
    def b(*a, mat=PLASTER):
        bm = bmesh.new(); box(bm, *a, mat=mat); parts.append(bm)
    b(-BAR_X, BAR_X, BAR_Y0, BAR_Y1, 0, EAVE)
    b(-STEM_X, STEM_X, STEM_Y0, BAR_Y0 + .5, 0, EAVE)
    for s in (-1, 1):                                               # end pavilions stand a little higher
        b(*sorted((s * 38, s * BAR_X)), BAR_Y0, BAR_Y1, 0, PAV)
    b(-17, 17, -14, BAR_Y1, 0, BLOCK)                               # central block
    b(-7.8, 7.8, TY - 7.8, TY + 7.8, BLOCK - .5, SHAFT)             # tower shaft
    b(-8.5, 8.5, TY - 8.5, TY + 8.5, SHAFT, SHAFT + 1.4)             # parapet band
    b(-5.6, 5.6, TY - 5.6, TY + 5.6, SHAFT + 1.4, LANT)            # lantern under the first dark roof
    b(-8, 8, BAR_Y1 - .5, 24.8, 0, 5.8)                             # porch
    for k in range(3):                                              # steps, widest at the bottom
        b(-6.8, 6.8, 24.6, 24.8 + 1.2 * (2 - k), 0, .42 * (k + 1), mat=STONE)
    for dx in (-7.6, 0, 7.6):                                       # porch piers
        b(dx - .6, dx + .6, 24.3, 25.0, 0, 5.8)
    b(-BAR_X - .35, BAR_X + .35, BAR_Y0 - .35, BAR_Y1 + .35, 0, 1.3, mat=STONE)      # plinth
    b(-STEM_X - .35, STEM_X + .35, STEM_Y0 - .35, BAR_Y0 + .6, 0, 1.3, mat=STONE)
    for x, y0, y1 in ((BAR_X, BAR_Y0, BAR_Y1), (STEM_X, STEM_Y0, BAR_Y0 + .5)):      # string course, cornice
        for z in (6.2, EAVE - .8):
            b(-x - .3, x + .3, y0 - .3, y1 + .3, z, z + .5)
    for z in (6.2, BLOCK - .8):
        b(-17.3, 17.3, -14.3, BAR_Y1 + .3, z, z + .5)
    for s in (-1, 1):
        b(*sorted((s * 37.8, s * (BAR_X + .3))), BAR_Y0 - .3, BAR_Y1 + .3, PAV - .8, PAV)
        for cx in (s * (BAR_X - .4), s * 38.4):                                       # pavilion pilasters
            for cy in (BAR_Y0, BAR_Y1):
                b(cx - .55, cx + .55, cy - .45, cy + .45, 1.3, PAV)
    for cx in (-17, 17):
        for cy in (-14, BAR_Y1):
            b(cx - .6, cx + .6, cy - .5, cy + .5, 1.3, BLOCK)
    for axis, wall, sign, u, w, z0, h, arch in specs():                            # a sill under every upper window
        if not arch and z0 < 15:
            lo, hi = sorted((wall, wall + sign * .3))
            (b(u - w / 2 - .3, u + w / 2 + .3, lo, hi, z0 - .3, z0, mat=SILL) if axis == 'y'
             else b(lo, hi, u - w / 2 - .3, u + w / 2 + .3, z0 - .3, z0, mat=SILL))
    def pilasters(a, c, wall, sign, z0, z1, skip=()):         # a vertical strip between every two bays
        n = max(1, round((c - a) / 4.3))
        for i in range(n + 1):
            x = a + i * (c - a) / n
            if not any(lo < x < hi for lo, hi in skip):
                lo, hi = sorted((wall - .1 * sign, wall + sign * .3))
                b(x - .3, x + .3, lo, hi, z0, z1)
    pilasters(-16, 16, BAR_Y1, 1, 6.7, BLOCK - .8, skip=((-3.2, 3.2),))
    for s in (-1, 1):
        for wall, sign in ((BAR_Y1, 1), (BAR_Y0, -1)):
            pilasters(*sorted((s * (BAR_X - 1.4), s * 38.6)), wall, sign, 1.3, PAV - .8)
    b(-2.5, 2.5, BAR_Y1 - .2, BAR_Y1 + 1.0, 7.2, 15.8)                              # niche above the porch
    b(-3.2, 3.2, BAR_Y1 - .2, BAR_Y1 + 1.5, 7.0, 7.5, mat=STONE)
    return parts


def specs():
    """Every window as (axis, wall, sign, u, width, z0, height, arch). One list drives the openings and the sills."""
    out = []
    def row(axis, wall, sign, a, b, z0, h, arch, w, skip=()):
        out.extend((axis, wall, sign, u, w, z0, h, arch) for u in bays(a, b) if not any(lo < u < hi for lo, hi in skip))
    both = lambda *a: (row(*a, 1.5, 3.9, True, 2.0), row(*a, 7.1, 3.5, False, 1.8))
    for a, b in ((-BAR_X + 1.4, -38.6), (-37.4, -17.9), (17.9, 37.4), (38.6, BAR_X - 1.4)):
        both('y', BAR_Y1, 1, a, b)                                                   # bar front
    for a, b in ((-16, -9.2), (9.2, 16)):
        row('y', BAR_Y1, 1, a, b, 1.5, 3.9, True, 2.0)
    row('y', BAR_Y1, 1, -16, 16, 7.1, 3.5, False, 1.8, skip=((-3.6, 3.6),))
    row('y', BAR_Y1, 1, -16, 16, 14.2, 4.2, False, 1.7, skip=((-4.2, 4.2),))
    row('y', BAR_Y1 + 1.0, 1, -.9, .9, 8.2, 4.6, True, 1.8)                          # niche window
    row('y', 24.9, 1, -6.2, 6.2, 1.8, 3.7, True, 2.4, skip=((-3.5, 3.5),))           # porch arches
    out.append(('y', 24.9, 1, 0, 3.0, .6, 4.4, True))                                # the door
    for a, b in ((-BAR_X + 1.4, -STEM_X - 1), (STEM_X + 1, BAR_X - 1.4)):
        both('y', BAR_Y0, -1, a, b)                                                  # bar back
    for sx in (-1, 1):
        both('x', sx * BAR_X, sx, BAR_Y0 + 2, BAR_Y1 - 2)                            # bar ends
        both('x', sx * STEM_X, sx, STEM_Y0 + 2, BAR_Y0 - 2)                          # stem sides
        row('x', sx * 7.8, sx, TY - 5.5, TY + 5.5, BLOCK + 1.2, 4.2, True, 1.9)      # tower shaft
        row('x', sx * 5.6, sx, TY - 3.5, TY + 3.5, SHAFT + 2.1, 2.0, False, 1.1)     # lantern
    both('y', STEM_Y0, -1, -STEM_X + 1.5, STEM_X - 1.5)                              # stem end
    for sy in (-1, 1):
        row('y', TY + sy * 7.8, sy, -5.5, 5.5, BLOCK + 1.2, 4.2, True, 1.9)
        row('y', TY + sy * 5.6, sy, -3.5, 3.5, SHAFT + 2.1, 2.0, False, 1.1)
    return out


def windows():
    cut = bmesh.new()
    for spec in specs():
        cutter(cut, *spec)
    return cut


def roofs():
    bm = bmesh.new()
    hip(bm, -38, 38, BAR_Y0, BAR_Y1, EAVE, 3.6, 9.5)                                 # wings
    for s in (-1, 1):
        hip(bm, *sorted((s * 38.1, s * BAR_X)), BAR_Y0, BAR_Y1, PAV, 5.6, 7.2)        # end pavilions
    hip(bm, -STEM_X, STEM_X, STEM_Y0, BAR_Y0 + .5, EAVE, 3.8, 9)                    # rear stem
    hip(bm, -17, 17, -14, BAR_Y1, BLOCK, 3.2, 6.5, over=1.6)                         # central block
    hip(bm, -8, 8, BAR_Y1 - .5, 24.8, 5.8, 1.5, 2.4, over=.9, mat=PORCH_ROOF)       # porch
    for s in (-1, 1):                                                                # low skirt roofs over the wings' ground floor
        hip(bm, *sorted((s * 18.2, s * 37.4)), BAR_Y1 - .1, BAR_Y1 + .1, 6.3, .6, 2.0, over=1.9, fascia=.3, mat=PORCH_ROOF)
    # tower: three dark hipped roofs, each on a dark neck, then the spire
    hip(bm, -5.6, 5.6, TY - 5.6, TY + 5.6, LANT, 2.0, 4.0, over=1.9, fascia=.5, mat=ROOF_DARK)
    box(bm, -2.8, 2.8, TY - 2.8, TY + 2.8, LANT + 1.9, LANT + 3.0, ROOF_DARK)
    hip(bm, -2.8, 2.8, TY - 2.8, TY + 2.8, LANT + 3.0, 1.7, 2.6, over=1.3, fascia=.45, mat=ROOF_DARK)
    box(bm, -1.8, 1.8, TY - 1.8, TY + 1.8, LANT + 4.6, LANT + 5.5, ROOF_DARK)
    hip(bm, -1.8, 1.8, TY - 1.8, TY + 1.8, LANT + 5.5, 1.6, 2.7, over=.9, fascia=.4, mat=ROOF_DARK)
    return bm


def details():
    """The spire with its six ornaments."""
    bm = bmesh.new()
    z0 = LANT + 7.1
    cone(bm, 0, TY, z0 - .1, .75, .45, 1.0, GOLD, 8)
    cone(bm, 0, TY, z0 + .9, .2, .14, 6.9, GOLD, 6)                  # the pole
    for i in range(6):                                              # the six ornaments of the "sate"
        ball(bm, 0, TY, z0 + 1.5 + i * 1.0, .6 - .06 * i, GOLD, 8, 5)
    cone(bm, 0, TY, z0 + 7.7, .14, .02, 1.6, GOLD, 6)
    return bm


lib.configure('gedung-sate', recess=RECESS, center=(CENTER_X, 0))
lib.run(solids, specs, roofs, details,
        outline=[(-BAR_X, BAR_Y1), (BAR_X, BAR_Y1), (BAR_X, BAR_Y0), (STEM_X, BAR_Y0), (STEM_X, STEM_Y0),
                 (-STEM_X, STEM_Y0), (-STEM_X, BAR_Y0), (-BAR_X, BAR_Y0)],
        views={   # name: (bearing, pitch, distance in metres, target)
            'flyto': (157, 55, 330, (0, 8, 14)), 'front': (180, 70, 130, (0, 8, 12)), 'behind': (-23, 50, 300, (0, 0, 14)),
            'tower': (165, 62, 80, (0, 4, 32)), 'low': (180, 82, 120, (0, 8, 14)), 'side': (90, 62, 260, (0, 0, 12)),
        })
