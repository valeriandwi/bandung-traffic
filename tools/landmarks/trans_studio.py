"""Trans Studio Bandung. OpenStreetMap mall 154204393, park 154204630, coaster 1494471130.
Heights estimated from photos, except the 50 m spike:
https://www.transentertainment.com/transstudio/bandung/arena/BD-6/racing-coaster
https://www.thethemeparkguy.com/park/trans-studio-bandung/trans-studio-bandung-21-big.jpg
https://biz.kompas.com/read/2020/07/22/080000028/memudahkan-pengunjung-untuk-parkir-smark-beroperasi-di-tsm-bandung
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import *
import lib

# Rounded outward from the two footprints, in metres along the mall's axes.
PARK = [(-92, -10), (-18, -10), (-18, 80), (70, 80), (70, 136),
        (-97, 186), (-112, 171), (-112, 133), (-92, 112)]
MALL = [(-39, -165), (-31, -181), (-19, -190), (-8, -192), (66, -192),
        (66, -120), (71, -120), (73, 10), (70, 84), (-27, 84), (-27, 0),
        (-39, -6), (-41, -73), (-13, -81)]
CANOPY = [(-32 + 24*math.cos(i*math.tau/40), -147 + 29*math.sin(i*math.tau/40)) for i in range(40)]


def join(bm, lo, hi, mat, lid):
    s = Shell(bm)
    s.face(lo[::-1], mat)
    for i in range(len(lo)):
        s.face([lo[i-1], lo[i], hi[i], hi[i-1]], mat)
    s.face(hi, lid)


def prism(bm, path, z, top, mat, lid=FLAT_ROOF):
    join(bm, [(*p, z) for p in path], [(*p, top) for p in path], mat, lid)


def solids():
    park, mall, drum = bmesh.new(), bmesh.new(), bmesh.new()
    prism(park, PARK, 0, 31, PLASTER)
    prism(mall, MALL, 0, 19, STONE)
    cone(drum, -33, -26, 0, 15, 15, 32, GLASS, 40)
    return [mall, park, drum, block(-10, 60, -121, 29, 17, 27, mat=ROOF_DARK)]


def roofs():
    bm = bmesh.new()
    # Stepped show halls with ochre fascias, and parallel roof bays over the shops.
    prism(bm, [(-90, -8), (-28, -8), (-28, 86), (68, 86), (68, 134),
               (-96, 183), (-110, 169), (-110, 135), (-90, 112)], 30, 35, ROOF)
    prism(bm, [(-84, 45), (-35, 38), (-35, 94), (42, 94), (-94, 164), (-94, 132), (-84, 119)],
          34, 39, ROOF)
    for x in (-74, -58, -42):
        hip(bm, x, x+7, 52, 111, 39, 1.4, 3.5, .2, mat=STONE)
    box(bm, -10, 60, -121, 29, 26.9, 28, FLAT_ROOF)
    for y in range(-117, 29, 12):
        box(bm, -10, 60, y, y+2, 27.9, 28.35, REVEAL)
    for y in (-177, -155, 42, 64):
        hip(bm, 3, 55, y, y+17, 19, 2.6, 8, .5, mat=DOME)
    # Glass pyramid and the pair of entrance canopies.
    hip(bm, -1, 39, -66, -26, 28.6, 20, 20, 0, .9, DOME)
    hip(bm, -42, -16, -77, -36, 20, 4, 12, 1, 1, PORCH_ROOF)
    prism(bm, CANOPY, 10, 11.5, ROOF_DARK, SILL)
    cone(bm, -33, -26, 31.8, 15.4, 15.4, .9, FLAT_ROOF, 40)
    return bm


def strut(bm, a, b, r, mat):
    axis = (Vector(b) - Vector(a)).normalized()
    u = axis.cross(Vector((0, 0, 1) if abs(axis.z) < .95 else (1, 0, 0))).normalized()
    v = axis.cross(u)
    lo, hi = [[Vector(p) + r*(u*math.cos(i*math.pi/3) + v*math.sin(i*math.pi/3))
               for i in range(6)] for p in (a, b)]
    join(bm, lo, hi, mat, mat)


def coaster(bm):
    # Launch out of the hall, bank over the truss, double back and rise into the rollback spike.
    path = [(-51, -8, 12), (-51, -39, 12), (-51, -62, 12)]
    for i in range(17):
        a = i*math.pi/16
        path.append((-63+12*math.cos(a), -73-14*math.sin(a), 12+15*math.sin(a)**2))
    for i in range(17):
        a = i*math.pi/16
        path.append((-66-9*math.cos(a), -41+15*math.sin(a), 12+7*math.sin(a)**2))
    for i in range(9):
        a = i*math.pi/16
        path.append((-57, -86-16*math.sin(a), 10+16*(1-math.cos(a))))
    path.append((-57, -102, 50))
    for a, b in zip(path, path[1:]):
        strut(bm, a, b, 1.35, GOLD)
    for x, y, z in path[1:36:2]:
        cone(bm, x, y, 0, .8, .65, z, GLASS, 6)
    for x in (-63, -51):
        strut(bm, (x, -105, 0), (-57, -103, 49), 1.1, GLASS)
        strut(bm, (x, -81, 0), (-57, -103, 41), .9, GLASS)
        for z in range(8, 41, 8):
            strut(bm, (x-(x+57)*z/49, -105+2*z/49, z), (-57, -102, z+7), .7, GLASS)
    for y in (-42, -57, -72):
        for x in (-75, -51):
            strut(bm, (x, y-14, 0), (x, y, 12), .6, GLASS)
            strut(bm, (x, y, 0), (x, y-14, 12), .6, GLASS)


def details():
    bm = bmesh.new()
    coaster(bm)
    # Vertical ribs on the glazed drum, mullions and the deep portal facing the hotels.
    for i in range(32):
        a = i*math.tau/32
        cone(bm, -33+15*math.cos(a), -26+15*math.sin(a), 0, .49, .49, 32.5, SILL)
    for z in (5, 17):
        cone(bm, -33, -26, z, 15.3, 15.3, .6, REVEAL, 40)
    box(bm, -8, 52, -123, -120, 0, 22, PORCH_ROOF)
    box(bm, -3, 47, -124, -122, 2, 19, GLASS)
    for x in range(0, 47, 5):
        box(bm, x, x+.6, -124.6, -123, 2, 19, REVEAL)
    for i in range(10, 31, 2):
        x, y = CANOPY[i]
        strut(bm, (x+4, y, 0), (x, y, 10), .7, SILL)
        strut(bm, (x, y, 11.5), (-28, -147, 11.5), .35, REVEAL)
    for z in (1, 6, 13):
        prism(bm, [(-40, -165), (-32, -182), (-18, -191), (-9, -180),
                   (-11, -82), (-15, -83)], z, z+3.5, GLASS, REVEAL)
    for y in range(-160, -90, 6):
        x = -39+(y+165)*26/84
        box(bm, x-2, x+2, y, y+1, 0, 19, SILL)
    for y in range(-186, 80, 10):
        x = 66 if y < -120 else 71
        box(bm, x-2, x+3, y, y+1.5, 0, 19.5, SILL)
    for z in (4, 10, 16):
        box(bm, 64, 66.5, -189, -120, z, z+2.5, GLASS)
        box(bm, 69, 73.5, -119, 80, z, z+2.5, GLASS)
        box(bm, -93, -91, -9, 110, z, z+2.5, STONE)
        box(bm, -42, -37, -72, -37, z, z+3, GLASS)
    for y in range(-8, 110, 10):
        box(bm, -93.5, -91, y, y+1.3, 0, 31, SILL)
    for x in range(-89, -49, 6):
        box(bm, x, x+3.8, -10.6, -9, 6, 26, DOME)
    # The pyramid's seams pick out its four slopes from above.
    for x in (-1, 39):
        for y in (-66, -26):
            strut(bm, (x, y, 28.6), (19, -46, 48.6), .55, SILL)
    for i in range(1, 5):
        d = 20-4*i
        hip(bm, 19-d, 19+d, -46-d, -46+d, 28.6+i*4, .4, .4, .32, .35, REVEAL)
    return bm


lib.configure('trans-studio', srgb={PLASTER: (195, 185, 168), STONE: (138, 132, 129),
              ROOF: (172, 135, 82), ROOF_DARK: (57, 60, 72), PORCH_ROOF: (139, 75, 78),
              GLASS: (59, 73, 89), DOME: (75, 125, 143), GOLD: (182, 212, 230),
              REVEAL: (130, 133, 132), FLAT_ROOF: (173, 172, 163)})
lib.run(solids, None, roofs, details, shadow=(1, 5),
        outline=PARK[:1] + MALL[-3:] + MALL[:8] + PARK[4:],
        views={'front': (45, 62, 730, (0, 0, 16)), 'behind': (-110, 52, 770, (0, 0, 16))})
