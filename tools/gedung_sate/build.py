"""Builds the detailed Gedung Sate model: site/dist/gedung-sate.<hash>.glb

Run headless, never in an open Blender session:
  /Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup \
      --python tools/gedung_sate/build.py -- [--out site/dist] [--preview DIR] [--fast] [--no-bake]

Shape: OpenStreetMap footprint (way 634270768: a 111 x 40 m bar and a 39 x 35 m rear stem, heading -1 deg,
origin = the landmark's `at` in site/dist/landmarks.js) and public photographs as reference only.
No photo, trace or downloaded model goes into the texture: every pixel is baked from the geometry below.

Axes here are Blender's: x east, y NORTH, z up, metres. The building front faces north (+y).
glTF export turns this into y up; the loader maps it back onto east, south, up.
"""
import bpy, bmesh, math, os, sys, hashlib
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
opt = lambda name, default=None: argv[argv.index(name) + 1] if name in argv else default
OUT = opt('--out', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'site', 'dist'))
PREVIEW = opt('--preview')
ATLAS_PNG = opt('--atlas')        # also save the atlas as a PNG, for looking at it
FAST = '--fast' in argv            # fewer samples, for iterating on the shape
NOBAKE = '--no-bake' in argv       # flat colours only, no bake and no export
SIZE = 1024
FASCIA = 1.0                       # 0 while building the roof volumes used to find hidden faces

# Material slots, in order. The index is shared by the building, the roofs and the window cutters.
PLASTER, STONE, ROOF, ROOF_DARK, GOLD, GLASS, REVEAL, PORCH_ROOF, SILL = range(9)
# Muted, about 70 % of the saturation of the real colours. Nothing near the road colours (red, yellow, green).
_srgb = {PLASTER: (200, 193, 178), STONE: (130, 124, 115), ROOF: (62, 52, 48), ROOF_DARK: (38, 35, 36),
         GOLD: (160, 142, 96), GLASS: (44, 54, 64), REVEAL: (96, 92, 85), PORCH_ROOF: (82, 62, 55), SILL: (190, 183, 168)}
COLORS = {k: tuple(((c / 255 + .055) / 1.055) ** 2.4 if c > 10 else c / 255 / 12.92 for c in v) for k, v in _srgb.items()}   # linear
CONSTANT = (GOLD, GLASS, REVEAL, SILL)   # flat colours: they share a few texels instead of taking atlas space
# Texel density per material relative to the walls: roofs are seen from far and are mostly flat.
DENSITY = {PLASTER: 1.0, STONE: .6, ROOF: .42, ROOF_DARK: .5, PORCH_ROOF: .6}
STRIP_V = .962                     # the atlas above this row holds the constant swatches and the shadow gradient


# ---------------------------------------------------------------- geometry helpers
class Shell:
    """Faces made in one call share vertices, so each primitive is one closed solid."""
    def __init__(self, bm):
        self.bm, self.cache = bm, {}

    def face(self, pts, mat):
        uniq = []
        for p in pts:
            key = tuple(round(c, 5) for c in p)
            if key not in self.cache:
                self.cache[key] = self.bm.verts.new(p)
            if self.cache[key] not in uniq:
                uniq.append(self.cache[key])
        if len(uniq) < 3:
            return
        try:
            self.bm.faces.new(uniq).material_index = mat
        except ValueError:
            pass


def box(bm, x0, x1, y0, y1, z0, z1, mat=PLASTER):
    s = Shell(bm)
    p = lambda x, y, z: (x, y, z)
    for q in (
        [p(x0, y0, z1), p(x1, y0, z1), p(x1, y1, z1), p(x0, y1, z1)],
        [p(x0, y0, z0), p(x0, y1, z0), p(x1, y1, z0), p(x1, y0, z0)],
        [p(x0, y1, z0), p(x0, y1, z1), p(x1, y1, z1), p(x1, y1, z0)],
        [p(x0, y0, z0), p(x1, y0, z0), p(x1, y0, z1), p(x0, y0, z1)],
        [p(x1, y0, z0), p(x1, y1, z0), p(x1, y1, z1), p(x1, y0, z1)],
        [p(x0, y0, z0), p(x0, y0, z1), p(x0, y1, z1), p(x0, y1, z0)],
    ):
        s.face(q, mat)


def hip(bm, x0, x1, y0, y1, z, rise, run, over=1.4, fascia=.4, mat=ROOF):
    """Hipped roof over the rectangle, with an eave overhang and a fascia band. A `run` that reaches the
    middle gives a ridge or a point; a smaller one leaves a flat top, seen only from steep views."""
    s = Shell(bm)
    fascia *= FASCIA
    x0, x1, y0, y1 = x0 - over, x1 + over, y0 - over, y1 + over
    run = min(run, (x1 - x0) / 2, (y1 - y0) / 2)
    ex = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    ix = [(x0 + run, y0 + run), (x1 - run, y0 + run), (x1 - run, y1 - run), (x0 + run, y1 - run)]
    top = z + rise
    for i in range(4):
        j = (i + 1) % 4
        s.face([(*ex[i], z), (*ex[j], z), (*ix[j], top), (*ix[i], top)], mat)
        s.face([(*ex[i], z - fascia), (*ex[j], z - fascia), (*ex[j], z), (*ex[i], z)], mat)
    s.face([(*p, top) for p in ix], mat)
    s.face([(*p, z - fascia) for p in reversed(ex)], mat)


def ball(bm, x, y, z, r, mat=PLASTER, seg=8, rings=5):
    s = Shell(bm)
    rows = [[(x + r * math.sin(math.pi * k / rings) * math.cos(2 * math.pi * i / seg),
              y + r * math.sin(math.pi * k / rings) * math.sin(2 * math.pi * i / seg),
              z - r * math.cos(math.pi * k / rings)) for i in range(seg)] for k in range(1, rings)]
    for k in range(len(rows) - 1):
        for i in range(seg):
            j = (i + 1) % seg
            s.face([rows[k][i], rows[k][j], rows[k + 1][j], rows[k + 1][i]], mat)
    for i in range(seg):
        j = (i + 1) % seg
        s.face([(x, y, z - r), rows[0][j], rows[0][i]], mat)
        s.face([(x, y, z + r), rows[-1][i], rows[-1][j]], mat)


def cone(bm, x, y, z, r0, r1, h, mat, seg=8):
    s = Shell(bm)
    ring = lambda r, zz: [(x + r * math.cos(2 * math.pi * i / seg), y + r * math.sin(2 * math.pi * i / seg), zz) for i in range(seg)]
    lo, hi = ring(r0, z), ring(r1, z + h)
    for i in range(seg):
        j = (i + 1) % seg
        s.face([lo[i], lo[j], hi[j], hi[i]], mat)
    s.face(list(reversed(lo)), mat)
    s.face(hi, mat)


def cutter(bm, axis, wall, sign, u, w, z0, h, arch, depth=None):
    """A window opening in a wall facing +-x or +-y. The deep cap is glass, the sides are reveals."""
    top = z0 + h
    if arch:
        spring = top - w / 2
        pts = [(u - w / 2, z0), (u + w / 2, z0)]
        pts += [(u + w / 2 * math.cos(math.pi * k / 6), spring + w / 2 * math.sin(math.pi * k / 6)) for k in range(7)]
    else:
        pts = [(u - w / 2, z0), (u + w / 2, z0), (u + w / 2, top), (u - w / 2, top)]
    c_in, c_out = wall - sign * (depth or RECESS), wall + sign * .6
    at = lambda c, p: (p[0], c, p[1]) if axis == 'y' else (c, p[0], p[1])
    s = Shell(bm)
    n = len(pts)
    s.face([at(c_out, p) for p in pts], REVEAL)
    s.face([at(c_in, p) for p in pts], GLASS)
    for i in range(n):
        j = (i + 1) % n
        s.face([at(c_in, pts[i]), at(c_in, pts[j]), at(c_out, pts[j]), at(c_out, pts[i])], REVEAL)


def bays(a, b, target=4.3):
    n = max(1, round((b - a) / target))
    return [a + (i + .5) * (b - a) / n for i in range(n)]


# ---------------------------------------------------------------- the building
# The footprint from OpenStreetMap, relative to the landmark point, grown by GROW and moved by CENTER_X (the digitised
# outline is a little skewed and sits 0.55 m west of the landmark point). The map still draws its own grey block for the
# building; with the walls this far out, window recesses (RECESS deep) stay in front of it and nothing shows through.
GROW, RECESS, CENTER_X = 1.1, .4, -.55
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
    for z, hw, rise in ((12.9, 3.0, 1.7), (15.3, 2.4, 1.8)):                         # niche tiers
        hip(bm, -hw, hw, BAR_Y1 - .2, BAR_Y1 + 1.0, z, rise, 1.8, over=.6, fascia=.3, mat=ROOF_DARK)
    # tower: three dark hipped roofs, each on a dark neck, then the spire
    hip(bm, -5.6, 5.6, TY - 5.6, TY + 5.6, LANT, 2.0, 4.0, over=1.9, fascia=.5, mat=ROOF_DARK)
    box(bm, -2.8, 2.8, TY - 2.8, TY + 2.8, LANT + 1.9, LANT + 3.0, ROOF_DARK)
    hip(bm, -2.8, 2.8, TY - 2.8, TY + 2.8, LANT + 3.0, 1.7, 2.6, over=1.3, fascia=.45, mat=ROOF_DARK)
    box(bm, -1.8, 1.8, TY - 1.8, TY + 1.8, LANT + 4.6, LANT + 5.5, ROOF_DARK)
    hip(bm, -1.8, 1.8, TY - 1.8, TY + 1.8, LANT + 5.5, 1.6, 2.7, over=.9, fascia=.4, mat=ROOF_DARK)
    return bm


def details():
    """The spire with its six ornaments, and the white finials."""
    bm = bmesh.new()
    z0 = LANT + 7.1
    cone(bm, 0, TY, z0 - .1, .75, .45, 1.0, GOLD, 8)
    cone(bm, 0, TY, z0 + .9, .2, .14, 6.9, GOLD, 6)                  # the pole
    for i in range(6):                                              # the six ornaments of the "sate"
        ball(bm, 0, TY, z0 + 1.5 + i * 1.0, .6 - .06 * i, GOLD, 8, 5)
    cone(bm, 0, TY, z0 + 7.7, .14, .02, 1.6, GOLD, 6)
    for x in (-8.5, 8.5):                                           # tower parapet finials
        for y in (TY - 8.5, TY + 8.5):
            ball(bm, x, y, SHAFT + 1.9, .55, SILL, 8, 4)
    for s in (-1, 1):
        for x in (s * 38.4, s * (BAR_X - .4)):
            ball(bm, x, BAR_Y1 + .1, PAV + .5, .5, SILL, 8, 4)
    return bm


def apron():
    """A flat strip around the footprint that carries the soft contact shadow (alpha gradient in the atlas)."""
    outline = [(-BAR_X, BAR_Y1), (BAR_X, BAR_Y1), (BAR_X, BAR_Y0), (STEM_X, BAR_Y0), (STEM_X, STEM_Y0),
               (-STEM_X, STEM_Y0), (-STEM_X, BAR_Y0), (-BAR_X, BAR_Y0)]   # clockwise seen from above
    n = len(outline)
    inner, outer = [], []
    for i in range(n):
        p, a, b = Vector(outline[i - 1]), Vector(outline[i]), Vector(outline[(i + 1) % n])
        d1, d2 = (a - p).normalized(), (b - a).normalized()
        n1, n2 = Vector((d1.y, -d1.x)), Vector((d2.y, -d2.x))             # outward normals
        m = (n1 + n2).normalized()
        k = 1 / max(.5, m.dot(n1))
        inner.append(a - m * k * .6)
        outer.append(a + m * k * 9.0)
    bm = bmesh.new()
    for i in range(n):
        j = (i + 1) % n
        q = [bm.verts.new((*inner[i], .12)), bm.verts.new((*inner[j], .12)),
             bm.verts.new((*outer[j], .12)), bm.verts.new((*outer[i], .12))]
        bm.faces.new(q)
    for f in bm.faces:
        f.normal_update()
        if f.normal.z < 0:
            f.normal_flip()
    return bm


# ---------------------------------------------------------------- scene plumbing
def mesh_object(bm, name):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    for m in MATS:
        me.materials.append(m)
    return ob


def recalc(ob):
    bm = bmesh.new(); bm.from_mesh(ob.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(ob.data); bm.free()


def boolean(ob, operand, op):
    m = ob.modifiers.new('b', 'BOOLEAN')
    m.operation, m.solver, m.operand_type, m.object = op, 'EXACT', 'OBJECT', operand
    m.material_mode = 'INDEX'
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier=m.name)


def build_materials():
    mats = []
    for i in range(9):
        mat = bpy.data.materials.new(f'm{i}')
        mat.use_nodes = True
        mat.diffuse_color = (*COLORS[i], 1)
        mats.append(mat)
    return mats


def shade_nodes(mat, image, idx):
    """Colour with a little weathering and a darker foot, so the bake has something to light."""
    t = mat.node_tree
    for n in list(t.nodes):
        t.nodes.remove(n)
    out = t.nodes.new('ShaderNodeOutputMaterial')
    bsdf = t.nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.inputs['Roughness'].default_value = .9
    tex = t.nodes.new('ShaderNodeTexCoord')
    noise = t.nodes.new('ShaderNodeTexNoise')
    noise.inputs['Scale'].default_value = .35 if idx in (ROOF, ROOF_DARK, PORCH_ROOF) else .22
    noise.inputs['Detail'].default_value = 6
    t.links.new(tex.outputs['Object'], noise.inputs['Vector'])
    ramp = t.nodes.new('ShaderNodeMapRange')
    ramp.inputs['From Min'].default_value, ramp.inputs['From Max'].default_value = .35, .65
    ramp.inputs['To Min'].default_value, ramp.inputs['To Max'].default_value = .88, 1.05
    t.links.new(noise.outputs['Fac'], ramp.inputs['Value'])
    sep = t.nodes.new('ShaderNodeSeparateXYZ')
    t.links.new(tex.outputs['Object'], sep.inputs['Vector'])
    foot = t.nodes.new('ShaderNodeMapRange')      # darker toward the ground: damp, and the contact shadow
    foot.inputs['From Min'].default_value, foot.inputs['From Max'].default_value = .2, 4.2
    foot.inputs['To Min'].default_value, foot.inputs['To Max'].default_value = .62, 1
    t.links.new(sep.outputs['Z'], foot.inputs['Value'])
    mul = t.nodes.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'
    t.links.new(ramp.outputs['Result'], mul.inputs[0]); t.links.new(foot.outputs['Result'], mul.inputs[1])
    mix = t.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'; mix.blend_type = 'MULTIPLY'
    mix.inputs['Factor'].default_value = 1
    mix.inputs[6].default_value = (*COLORS[idx], 1)
    grey = t.nodes.new('ShaderNodeCombineXYZ')
    for k in range(3):
        t.links.new(mul.outputs['Value'], grey.inputs[k])
    t.links.new(grey.outputs['Vector'], mix.inputs[7])
    t.links.new(mix.outputs[2], bsdf.inputs['Base Color'])
    t.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    node = t.nodes.new('ShaderNodeTexImage')   # the bake target: unconnected, but active
    node.image = image
    t.nodes.active = node
    node.select = True


def island_scale(bm, uv, factors):
    """Scale each UV island about its centre by the factor of the material that covers most of it."""
    seen, islands = set(), []
    for f0 in bm.faces:
        if not f0.select or f0.index in seen:
            continue
        seen.add(f0.index)
        stack, isl = [f0], []
        while stack:
            f = stack.pop()
            isl.append(f)
            for l in f.loops:
                other = l.link_loop_radial_next
                g = other.face
                if g == f or not g.select or g.index in seen:
                    continue
                if ((l[uv].uv - other.link_loop_next[uv].uv).length < 1e-5
                        and (l.link_loop_next[uv].uv - other[uv].uv).length < 1e-5):
                    seen.add(g.index)
                    stack.append(g)
        islands.append(isl)
    for isl in islands:
        area = {}
        for f in isl:
            area[f.material_index] = area.get(f.material_index, 0) + f.calc_area()
        k = factors.get(max(area, key=area.get), 1.0)
        us = [l[uv].uv for f in isl for l in f.loops]
        cx = sum(u.x for u in us) / len(us); cy = sum(u.y for u in us) / len(us)
        for f in isl:
            for l in f.loops:
                l[uv].uv = (cx + (l[uv].uv.x - cx) * k, cy + (l[uv].uv.y - cy) * k)
    return len(islands)


def swatch(idx):
    """UV centre of a constant colour's texel block, inside the strip at the top of the atlas."""
    return ((CONSTANT.index(idx) + .5) / 8, .988)


def drop_hidden(ob, solids, self_test=True):
    """Delete faces that lie inside `solid` (the masonry) or inside another shell of the same object,
    so no atlas space is spent on roofs buried in walls. A ray straight up: an odd number of crossings is inside."""
    from mathutils.bvhtree import BVHTree
    bm = bmesh.new(); bm.from_mesh(ob.data)
    # shell id of every face (edge-connected pieces)
    shell, n = {}, 0
    for f in bm.faces:
        if f.index in shell:
            continue
        stack = [f]; shell[f.index] = n
        while stack:
            g = stack.pop()
            for e in g.edges:
                for h in e.link_faces:
                    if h.index not in shell:
                        shell[h.index] = n; stack.append(h)
        n += 1
    own = BVHTree.FromBMesh(bm)
    others = [BVHTree.FromObject(o, bpy.context.evaluated_depsgraph_get()) for o in solids]
    up = Vector((0, 0, 1))
    def inside(tree, p, skip=None):
        counts, origin = {}, p
        for _ in range(40):
            loc, nor, idx, dist = tree.ray_cast(origin, up)
            if loc is None:
                break
            k = shell.get(idx, 0) if tree is own else 0
            counts[k] = counts.get(k, 0) + 1
            origin = loc + up * 1e-4
        return any(c % 2 and k != skip for k, c in counts.items())
    kill = []
    for f in bm.faces:
        c = f.calc_center_median()
        pts = [c + f.normal * .03] + [v.co * .9 + c * .1 + f.normal * .03 for v in f.verts]
        # only a face that is wholly buried goes: a big face with one corner outside stays
        if all(any(inside(t, p) for t in others) or (self_test and inside(own, p, skip=shell[f.index])) for p in pts):
            kill.append(f)
    bmesh.ops.delete(bm, geom=kill, context='FACES')
    bm.to_mesh(ob.data); bm.free()
    return len(kill)


def build_mass():
    parts = [mesh_object(p, 'p') for p in solids()]
    body = parts[0]
    for ob in parts[1:]:
        recalc(ob)
    recalc(body)
    for ob in parts[1:]:
        boolean(body, ob, 'UNION')
        bpy.data.objects.remove(ob)
    bm = bmesh.new(); bm.from_mesh(body.data)
    bmesh.ops.dissolve_limit(bm, angle_limit=math.radians(.5), verts=bm.verts, edges=bm.edges, delimit={'MATERIAL'})
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.normal.z < -.9], context='FACES')   # undersides, never seen
    bm.to_mesh(body.data); bm.free()
    cut = mesh_object(windows(), 'cut')
    recalc(cut)
    boolean(body, cut, 'DIFFERENCE')
    bpy.data.objects.remove(cut)
    roof, det = mesh_object(roofs(), 'roof'), mesh_object(details(), 'det')
    for ob in (roof, det):
        recalc(ob)
        bm = bmesh.new(); bm.from_mesh(ob.data)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.normal.z < -.99], context='FACES')   # eave undersides
        bm.to_mesh(ob.data); bm.free()
        print('HIDDEN FACES DROPPED', ob.name, drop_hidden(ob, [body]))
        ob.select_set(True)
    global FASCIA
    FASCIA = 0.0       # the attic volume of each roof, to find wall tops buried under it
    volume = mesh_object(roofs(), 'volume'); recalc(volume)
    FASCIA = 1.0
    print('HIDDEN FACES DROPPED body', drop_hidden(body, [volume], self_test=False))
    bpy.data.objects.remove(volume)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    body.name = 'body'
    return body


def unwrap(scene, body):
    bm = bmesh.new(); bm.from_mesh(body.data)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    for f in bm.faces:
        f.select = f.material_index not in CONSTANT
    bm.to_mesh(body.data); bm.free()
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True); bpy.context.view_layer.objects.active = body
    scene.tool_settings.use_uv_select_sync = True
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(40), island_margin=0.0, area_weight=0.0, correct_aspect=True,
                             scale_to_bounds=False)
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode='OBJECT')
    bm = bmesh.new(); bm.from_mesh(body.data)
    bm.faces.index_update()
    islands = island_scale(bm, bm.loops.layers.uv.active, DENSITY)
    bm.to_mesh(body.data); bm.free()
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.pack_islands(udim_source='CLOSEST_UDIM', rotate=True, margin_method='ADD', margin=.003, shape_method='CONCAVE')
    bpy.ops.object.mode_set(mode='OBJECT')
    bm = bmesh.new(); bm.from_mesh(body.data)
    uv = bm.loops.layers.uv.active
    for f in bm.faces:
        for l in f.loops:
            l[uv].uv = swatch(f.material_index) if f.material_index in CONSTANT else (l[uv].uv.x, l[uv].uv.y * STRIP_V)
    tris = len(bm.faces)
    bm.to_mesh(body.data); bm.free()
    print('ISLANDS', islands, 'TRIANGLES', tris)


def main():
    global MATS
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    MATS = build_materials()
    atlas = bpy.data.images.new('atlas', SIZE, SIZE, alpha=True)
    atlas.colorspace_settings.name = 'sRGB'
    for i, m in enumerate(MATS):
        shade_nodes(m, atlas, i)
    body = build_mass()
    unwrap(scene, body)

    shadow = mesh_object(apron(), 'shadow')
    shadow.data.uv_layers.new(name='UVMap')
    bm = bmesh.new(); bm.from_mesh(shadow.data)
    uv = bm.loops.layers.uv.verify()
    for f in bm.faces:       # u: footprint edge (opaque) to rim (clear). v: the gradient rows of the strip
        for l, u in zip(f.loops, (0, 0, 1, 1)):
            l[uv].uv = (.02 + .96 * u, .975)
    bm.to_mesh(shadow.data); bm.free()

    for ob in (body, shadow):
        ob.location.x = CENTER_X
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.transform_apply(location=True)
    if not NOBAKE:
        bake(scene, body, atlas)
        finish_atlas(atlas)
        export(body, shadow, atlas)
        if ATLAS_PNG:
            atlas.filepath_raw, atlas.file_format = ATLAS_PNG, 'PNG'
            atlas.save()
    if PREVIEW:
        preview(scene, body, shadow, atlas)


def bake(scene, body, atlas):
    scene.render.engine = 'CYCLES'
    cy = scene.cycles
    cy.device = 'CPU'
    cy.samples = 24 if FAST else 160
    cy.use_denoising = False
    cy.max_bounces = cy.diffuse_bounces = 3
    g = bmesh.new(); box(g, -400, 400, -400, 400, -1, 0)      # a dark ground: no bounce, a natural dark foot
    gob = mesh_object(g, 'ground')
    gm = bpy.data.materials.new('ground'); gm.use_nodes = True
    gm.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = (.05, .05, .05, 1)
    gob.data.materials.clear(); gob.data.materials.append(gm)
    world = bpy.data.worlds.new('w'); scene.world = world; world.use_nodes = True
    bg = world.node_tree.nodes['Background']          # soft light: cool sky, warm key from the north-west, faint rim
    bg.inputs['Color'].default_value = (.70, .77, .90, 1); bg.inputs['Strength'].default_value = .85
    def sun(name, strength, color, azimuth, elevation, angle):
        d = bpy.data.lights.new(name, 'SUN'); d.energy, d.color, d.angle = strength, color, math.radians(angle)
        o = bpy.data.objects.new(name, d); bpy.context.collection.objects.link(o)
        az, el = math.radians(azimuth), math.radians(elevation)   # azimuth: degrees from north, clockwise
        o.rotation_euler = Vector((math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el))).to_track_quat('Z', 'Y').to_euler()
    sun('key', 2.4, (1.0, .93, .82), -35, 48, 14)
    sun('rim', .75, (.80, .88, 1.0), 150, 22, 10)
    bpy.ops.object.select_all(action='DESELECT')
    body.select_set(True); bpy.context.view_layer.objects.active = body
    bpy.ops.object.bake(type='COMBINED', margin=4, margin_type='EXTEND', use_clear=True)
    for o in list(bpy.data.objects):
        if o.name in ('ground', 'key', 'rim'):
            bpy.data.objects.remove(o)


def srgb(lin):
    lin = np.array(lin)
    return np.where(lin <= .0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - .055)


def finish_atlas(atlas):
    """Paint the flat swatches and the shadow gradient into the strip at the top."""
    px = np.empty(SIZE * SIZE * 4, dtype=np.float32)
    atlas.pixels.foreach_get(px)
    a = px.reshape(SIZE, SIZE, 4)         # row 0 is the bottom of the image, like v = 0
    a[:, :, 3] = 1
    top0 = int(STRIP_V * SIZE)
    a[top0:, :, :3] = 0
    for idx in CONSTANT:
        c = CONSTANT.index(idx) * (SIZE // 8)
        a[top0 + 6:SIZE - 2, c + 6:c + SIZE // 8 - 6, :3] = srgb(COLORS[idx])
    xs = np.linspace(0, 1, SIZE)
    row0 = int(.975 * SIZE) - 3
    a[row0:row0 + 6, :, :3] = (.03, .035, .04)
    a[row0:row0 + 6, :, 3] = ((1 - np.clip((xs - .02) / .96, 0, 1)) ** 2.2) * .55
    atlas.pixels.foreach_set(a.reshape(-1))
    atlas.update()


def export(body, shadow, atlas):
    """Two objects share the atlas. The loader draws both unlit, the second with the atlas alpha."""
    for name, ob in (('body', body), ('shadow', shadow)):
        mat = bpy.data.materials.new(name); mat.use_nodes = True
        mat.use_backface_culling = True
        t = mat.node_tree
        img = t.nodes.new('ShaderNodeTexImage'); img.image = atlas
        bsdf = t.nodes['Principled BSDF']
        t.links.new(img.outputs['Color'], bsdf.inputs['Base Color'])
        if name == 'shadow':
            t.links.new(img.outputs['Alpha'], bsdf.inputs['Alpha'])
        ob.data.materials.clear(); ob.data.materials.append(mat)
    for ob in bpy.data.objects:
        ob.select_set(ob in (body, shadow))
    os.makedirs(OUT, exist_ok=True)
    tmp = os.path.join(OUT, '_gedung-sate.glb')
    bpy.ops.export_scene.gltf(
        filepath=tmp, export_format='GLB', use_selection=True, export_apply=True, export_yup=True,
        export_normals=False, export_texcoords=True, export_vertex_color='NONE', export_attributes=False,
        export_image_format='WEBP', export_image_quality=60 if FAST else 82,
        export_materials='EXPORT', export_cameras=False, export_lights=False, export_extras=False,
        export_meshopt_compression_enable=True, export_meshopt_extension='EXT_meshopt_compression',
        export_draco_mesh_compression_enable=False)
    data = open(tmp, 'rb').read()
    name = f'gedung-sate.{hashlib.sha256(data).hexdigest()[:8]}.glb'
    for old in os.listdir(OUT):
        if old.startswith('gedung-sate.') and old.endswith('.glb'):
            os.remove(os.path.join(OUT, old))
    os.replace(tmp, os.path.join(OUT, name))
    print('WROTE', name, len(data), 'bytes')


def preview(scene, body, shadow, atlas):
    """Unlit renders from the app's camera angle and from closer. With --no-bake, flat material colours."""
    os.makedirs(PREVIEW, exist_ok=True)
    scene.render.engine = 'BLENDER_WORKBENCH'
    sh = scene.display.shading
    sh.light, sh.show_shadows = ('STUDIO' if NOBAKE else 'FLAT'), False
    sh.color_type = 'MATERIAL' if NOBAKE else 'TEXTURE'
    sh.background_type = 'VIEWPORT'; sh.background_color = (.02, .021, .024)
    scene.render.resolution_x, scene.render.resolution_y = 1100, 760
    scene.render.image_settings.file_format = 'PNG'
    scene.view_settings.view_transform = 'Standard'
    g = bmesh.new(); box(g, -300, 300, -300, 300, -.3, -.02); gob = mesh_object(g, 'g')
    gm = bpy.data.materials.new('g'); gm.use_nodes = False; gm.diffuse_color = (.02, .021, .024, 1)
    gob.data.materials.clear(); gob.data.materials.append(gm)
    shadow.hide_render = NOBAKE
    cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam')); bpy.context.collection.objects.link(cam)
    cam.data.angle = math.radians(36.87); cam.data.clip_end = 3000
    scene.camera = cam
    views = {   # name: (bearing, pitch, distance in metres, target)
        'flyto': (157, 55, 330, (0, 8, 14)), 'front': (180, 70, 130, (0, 8, 12)), 'behind': (-23, 50, 300, (0, 0, 14)),
        'tower': (165, 62, 80, (0, 4, 32)), 'low': (180, 82, 120, (0, 8, 14)), 'side': (90, 62, 260, (0, 0, 12)),
    }
    for name, (bearing, pitch, dist, tgt) in views.items():
        b, p = math.radians(bearing), math.radians(pitch)
        d = Vector((math.sin(b) * math.sin(p), math.cos(b) * math.sin(p), -math.cos(p)))   # view direction
        cam.location = Vector(tgt) - d * dist
        cam.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = os.path.join(PREVIEW, f'{name}.png')
        bpy.ops.render.render(write_still=True)


main()
