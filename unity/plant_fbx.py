"""Builds the Lastwaechter plant corner in Blender and exports it for the
Unity twin as Assets/Plant/Lastwaechter.fbx plus Lastwaechter.materials.json.

    blender -b --factory-startup -P unity/plant_fbx.py

Real sizes, metres, Z up, the viewer stands at -Y. One corner of a small
factory: grid connection with the main meter, the Lastwaechter PLC cabinet
with its three lamps, a 22 kW screw compressor with an air tank, a 9 kW heat
pump outdoor unit and two 11 kW wallboxes with parked cars. Sizes are typical
for such devices, not data of a real product.

Parts the twin moves or lights get fixed names, read by Station.cs:
CompFan, HpFan, Needle, Car1, Car2, Wb1Led, Wb2Led, Wb1Cable, Wb2Cable, the
lamps LampDim, LampShed, LampFault and the text anchors MeterText, PlcText,
CompText, HpText, Wb1Text, Wb2Text.
"""
import json
import math
import os

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "Assets", "Plant", "Lastwaechter.fbx")
DEG = math.pi / 180
WALL_Y = 3.0
CAR_Y = WALL_Y - 3.05          # car centre, 0.9 m from the wall
PORT_Y = CAR_Y + 1.62          # charge port on the front left fender


def lin(hexcol):
    out = []
    for i in (0, 2, 4):
        c = int(hexcol[i:i + 2], 16) / 255
        out.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return tuple(out)


MATS = {}


def mat(name, col, metal=0.0, rough=0.5, coat=0.0):
    if name not in MATS:
        m = bpy.data.materials.new(name)
        p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        p.inputs["Base Color"].default_value = (*lin(col), 1)
        p.inputs["Metallic"].default_value = metal
        p.inputs["Roughness"].default_value = rough
        p.inputs["Coat Weight"].default_value = coat
        MATS[name] = m
    return MATS[name]


CONCRETE = mat("concrete", "8C8C8A", rough=0.85)
WALL = mat("wall_paint", "D2D4D2", rough=0.85)
RAL7035 = mat("light_grey", "C9CDC9", rough=0.5)
ANTHRACITE = mat("anthracite", "383E42", rough=0.45)
GALV = mat("galvanised", "A8ACAF", metal=0.9, rough=0.45)
BLACK = mat("black_plastic", "161616", rough=0.5)
TANK = mat("tank_paint", "5D6D74", metal=0.3, rough=0.35, coat=0.5)
WHITE = mat("white_sheet", "E8EAEA", rough=0.4)
GRILLE = mat("grille", "1C1C1C", metal=0.5, rough=0.45)
BLADE = mat("fan_blade", "2C2E30", rough=0.5)
CAR1 = mat("car_dark", "2B3036", metal=0.7, rough=0.25, coat=1.0)
CAR2 = mat("car_white", "E9EBEC", rough=0.25, coat=1.0)
GLASS = mat("car_glass", "0B0F14", metal=0.3, rough=0.05)
TIRE = mat("tire", "121212", rough=0.85)
RIM = mat("rim", "C0C4C8", metal=1.0, rough=0.3)
LENS = mat("lens", "EFEFEF", rough=0.1)
TAIL = mat("tail_light", "6A0D0D", rough=0.2)
WB_BODY = mat("wallbox_body", "F2F2F2", rough=0.35)
WB_FACE = mat("wallbox_face", "202224", rough=0.3)
LABEL = mat("label_dark", "2B2B2B", rough=0.4)
INK = mat("label_white", "F2F2F2", rough=0.5)
LCD = mat("display", "1B2420", rough=0.2)
LINE = mat("floor_line", "EDEDED", rough=0.6)
YELLOW = mat("safety_yellow", "F0BE00", rough=0.4)
GAUGE = mat("gauge_face", "F2F2F2", rough=0.3)
NEEDLE = mat("needle", "B0231B", rough=0.4)
CHROME = mat("chrome", "EDEDED", metal=1.0, rough=0.1)
# Lamps, LED bars and cables the twin lights: off colour here, on colour in the JSON.
LAMPS = {"lamp_dim": ("D89400", "3A2A06", 0.6), "lamp_shed": ("D89400", "3A2A06", 0.6),
         "lamp_fault": ("D82020", "380B0A", 0.6), "wb1_led": ("2F8FFF", "1A1C1E", 2.5),
         "wb2_led": ("2F8FFF", "1A1C1E", 2.5), "wb1_cable": ("2F8FFF", "2A2C2E", 0.25),
         "wb2_cable": ("2F8FFF", "2A2C2E", 0.25)}
for k, (on, off, e) in LAMPS.items():
    mat(k, off, rough=0.3 if "cable" not in k else 0.6)


# ------------------------------------------------------------------ geometry

def link(ob, parent):
    bpy.context.scene.collection.objects.link(ob)
    if parent is not None:
        ob.parent = parent
    return ob


def mesh_obj(name, bm, m, parent=None):
    for f in bm.faces:
        f.smooth = True
    for e in bm.edges:
        if len(e.link_faces) != 2 or e.calc_face_angle(0) > 35 * DEG:
            e.smooth = False
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(m)
    return link(bpy.data.objects.new(name, me), parent)


def box(lo, hi, m, name="box", bevel=0.0, parent=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    lo, hi = Vector(lo), Vector(hi)
    for v in bm.verts:
        t = v.co + Vector((0.5, 0.5, 0.5))
        v.co = Vector([lo[i] + t[i] * (hi[i] - lo[i]) for i in range(3)])
    if bevel:
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=3,
                        affect="EDGES", profile=0.5, clamp_overlap=True)
    return mesh_obj(name, bm, m, parent)


AXIS = {"Z": Matrix.Identity(4), "X": Matrix.Rotation(90 * DEG, 4, "Y"),
        "Y": Matrix.Rotation(-90 * DEG, 4, "X")}


def cyl(c, r, h, m, axis="Z", seg=40, name="cyl", parent=None, r2=None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r,
                          radius2=r if r2 is None else r2, depth=h)
    bmesh.ops.transform(bm, verts=bm.verts, matrix=Matrix.Translation(c) @ AXIS[axis])
    return mesh_obj(name, bm, m, parent)


def sphere(c, r, m, scale=(1, 1, 1), name="sphere", parent=None):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=r)
    bmesh.ops.transform(bm, verts=bm.verts, matrix=Matrix.Translation(c) @ Matrix.Diagonal((*scale, 1)))
    return mesh_obj(name, bm, m, parent)


def group(name, loc, rot=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    e.rotation_euler = rot
    return link(e, parent)


def text(body, loc, size, m, rot=(90 * DEG, 0, 0), align="CENTER", parent=None):
    cu = bpy.data.curves.new("text", "FONT")
    cu.body = body
    cu.size = size
    cu.align_x = align
    cu.align_y = "CENTER"
    cu.materials.append(m)
    ob = bpy.data.objects.new("text", cu)
    ob.location = loc
    ob.rotation_euler = rot
    return link(ob, parent)


def plate(body, centre, w, h, size):
    """Sign plate facing -Y, white on #2B2B2B like the Sortierband signs."""
    x, y, z = centre
    box((x - w / 2, y - 0.006, z - h / 2), (x + w / 2, y, z + h / 2), LABEL, "plate", 0.002)
    text(body, (x, y - 0.0065, z), size, INK)


def display(name, centre, w, h):
    """Dark display window; the twin writes its text at the anchor."""
    x, y, z = centre
    box((x - w / 2, y - 0.004, z - h / 2), (x + w / 2, y, z + h / 2), LCD, name + "_window", 0.002)
    group(name, (x - w / 2 + 0.02, y - 0.0045, z), (90 * DEG, 0, 0))


def tube(points, r, m, name="tube"):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r
    cu.bevel_resolution = 4
    cu.use_fill_caps = True
    sp = cu.splines.new("NURBS")
    sp.points.add(len(points) - 1)
    for p, c in zip(sp.points, points):
        p.co = (*c, 1.0)
    sp.order_u = 3
    sp.use_endpoint_u = True
    sp.resolution_u = 24
    cu.materials.append(m)
    return link(bpy.data.objects.new(name, cu), None)


def fan(name, c, r, blades, axis_rot):
    """Fan rotor in its own group; the twin spins the group about its local Z."""
    g = group(name, c, axis_rot)
    cyl((0, 0, 0), r * 0.18, 0.06, BLACK, parent=g)
    for i in range(blades):
        a = i * 2 * math.pi / blades
        b = box((-0.045, 0.0, -0.006), (0.045, r * 0.95, 0.006), BLADE, "blade", 0.004, g)
        b.matrix_basis = Matrix.Rotation(a, 4, "Z") @ Matrix.Rotation(18 * DEG, 4, "Y")
    return g


# --------------------------------------------------------------------- scene

def planar_uv(ob, axes, tile):
    """World-scale UVs, one texture tile per `tile` metres, for the concrete."""
    me = ob.data
    uv = me.uv_layers.new(name="UVMap")
    for loop in me.loops:
        co = me.vertices[loop.vertex_index].co
        uv.data[loop.index].uv = (co[axes[0]] / tile, co[axes[1]] / tile)


def room():
    planar_uv(box((-8.0, -6.0, -0.02), (8.0, WALL_Y, 0.0), CONCRETE, "floor"), (0, 1), 2.0)
    planar_uv(box((-8.0, WALL_Y, 0.0), (8.0, WALL_Y + 0.2, 4.2), WALL, "wall"), (0, 2), 2.0)
    for x0 in (-8.2, 8.0):   # side walls close the corner
        planar_uv(box((x0, -6.0, 0.0), (x0 + 0.2, WALL_Y + 0.2, 4.2), WALL, "side_wall"), (1, 2), 2.0)
    box((-8.0, WALL_Y - 0.01, 0.0), (8.0, WALL_Y, 0.10), ANTHRACITE, "skirting")
    # cable tray along the wall, 2.7 m high, with drops to every device
    for y in (WALL_Y - 0.36, WALL_Y - 0.06):
        box((-7.6, y, 2.66), (7.6, y + 0.02, 2.76), GALV, "tray_side")
    box((-7.6, WALL_Y - 0.36, 2.65), (7.6, WALL_Y - 0.04, 2.665), GALV, "tray_floor")
    for x in range(-7, 8):
        box((x - 0.02, WALL_Y - 0.04, 2.6), (x + 0.02, WALL_Y, 2.8), GALV, "tray_bracket")
    for x, top in ((-5.2, 2.0), (-3.95, 1.9), (-2.6, 1.3), (0.7, 1.45), (2.3, 1.45), (5.05, 1.45)):
        box((x - 0.05, WALL_Y - 0.08, top), (x + 0.05, WALL_Y - 0.02, 2.65), GALV, "conduit")
    # parking bays
    for x in (1.75, 4.5, 7.25):
        box((x - 0.05, -3.0, 0.0), (x + 0.05, WALL_Y - 0.3, 0.003), LINE, "bay_line")
    for x in (1.75, 4.5, 7.25):
        cyl((x, WALL_Y - 0.55, 0.45), 0.08, 0.9, YELLOW, name="bollard")


def grid_cabinet():
    x0, x1, y0, h = -5.8, -4.6, WALL_Y - 0.4, 2.0
    box((x0, y0, 0.1), (x1, WALL_Y - 0.02, h), RAL7035, "meter_cabinet", 0.01)
    box((x0 - 0.02, y0 - 0.03, 0.0), (x1 + 0.02, WALL_Y, 0.1), ANTHRACITE, "plinth")
    box((x0 + 0.01, y0 - 0.008, 0.12), ((x0 + x1) / 2 - 0.005, y0, h - 0.02), RAL7035, "door", 0.004)
    box(((x0 + x1) / 2 + 0.005, y0 - 0.008, 0.12), (x1 - 0.01, y0, h - 0.02), RAL7035, "door", 0.004)
    for x in ((x0 + x1) / 2 - 0.06, (x0 + x1) / 2 + 0.04):
        box((x, y0 - 0.03, 1.0), (x + 0.02, y0 - 0.008, 1.15), BLACK, "handle", 0.004)
    # meter window with the digits the twin writes
    box((x0 + 0.08, y0 - 0.012, 1.35), (x0 + 0.52, y0 - 0.006, 1.62), BLACK, "meter_frame", 0.006)
    display("MeterText", (x0 + 0.30, y0 - 0.012, 1.485), 0.38, 0.2)
    plate("GRID CONNECTION\nMAIN METER", ((x0 + x1) / 2, y0 - 0.01, 1.82), 0.62, 0.16, 0.045)


def plc_cabinet():
    x0, x1, y0 = -4.35, -3.55, WALL_Y - 0.3
    box((x0, y0, 0.9), (x1, WALL_Y - 0.02, 1.9), RAL7035, "plc_cabinet", 0.008)
    box((x0 + 0.01, y0 - 0.008, 0.91), (x1 - 0.01, y0, 1.89), RAL7035, "plc_door", 0.004)
    display("PlcText", ((x0 + x1) / 2, y0 - 0.008, 1.55), 0.56, 0.3)
    for i, (name, word) in enumerate((("LampDim", "DIM"), ("LampShed", "SHED"), ("LampFault", "FAULT"))):
        x = x0 + 0.18 + i * 0.22
        cyl((x, y0 - 0.02, 1.2), 0.03, 0.03, ANTHRACITE, "Y")
        cyl((x, y0 - 0.04, 1.2), 0.022, 0.02, MATS["lamp_" + word.lower()], "Y", name=name)
        text(word, (x, y0 - 0.009, 1.11), 0.03, BLACK)
    plate("LASTWAECHTER PLC", ((x0 + x1) / 2, y0 - 0.01, 1.78), 0.6, 0.09, 0.04)


def compressor():
    x0, x1, y0, y1, h = -3.1, -2.1, WALL_Y - 1.45, WALL_Y - 0.6, 1.3
    box((x0, y0, 0.08), (x1, y1, h), RAL7035, "compressor", 0.02)
    box((x0 - 0.03, y0 - 0.03, 0.0), (x1 + 0.03, y1 + 0.03, 0.08), ANTHRACITE, "base_frame", 0.004)
    box((x0 + 0.04, y0 - 0.01, 0.15), (x1 - 0.04, y0, h - 0.08), ANTHRACITE, "front_panel", 0.006)
    # cooling air outlet on top with the fan behind the grille
    cyl(((x0 + x1) / 2, (y0 + y1) / 2, h + 0.005), 0.3, 0.01, GRILLE)
    fan("CompFan", ((x0 + x1) / 2, (y0 + y1) / 2, h - 0.13), 0.28, 7, (0, 0, 0))
    for i in range(7):
        box((x0 + 0.2, y0 - 0.012, 0.25 + i * 0.05), (x1 - 0.2, y0 - 0.002, 0.27 + i * 0.05), GRILLE, "louvre")
    display("CompText", ((x0 + x1) / 2, y0 - 0.012, 1.0), 0.42, 0.14)
    plate("AIR COMPRESSOR 22 kW", ((x0 + x1) / 2, y0 - 0.012, 1.17), 0.6, 0.08, 0.035)
    # air tank 500 l on feet, with the pressure gauge the twin moves
    tx, ty = -1.55, WALL_Y - 0.75
    cyl((tx, ty, 0.95), 0.32, 1.3, TANK, seg=48)
    sphere((tx, ty, 1.6), 0.32, TANK, (1, 1, 0.45))
    sphere((tx, ty, 0.3), 0.32, TANK, (1, 1, 0.45))
    for a in (0, 120, 240):
        c = Vector((tx + 0.25 * math.cos(a * DEG), ty + 0.25 * math.sin(a * DEG), 0.0))
        box(c + Vector((-0.03, -0.03, 0)), c + Vector((0.03, 0.03, 0.28)), ANTHRACITE, "foot")
    gx, gy, gz = tx, ty - 0.34, 1.25
    cyl((gx, gy + 0.02, gz), 0.012, 0.05, CHROME, "Y")
    cyl((gx, gy - 0.01, gz), 0.075, 0.03, CHROME, "Y")
    cyl((gx, gy - 0.026, gz), 0.068, 0.002, GAUGE, "Y")
    for i in range(11):   # 0 to 10 bar over 270 degrees
        a = (225 - i * 27) * DEG
        c = Vector((gx + 0.055 * math.cos(a), gy - 0.028, gz + 0.055 * math.sin(a)))
        box(c - Vector((0.002, 0.001, 0.002)), c + Vector((0.002, 0, 0.002)), BLACK, "tick")
    n = group("Needle", (gx, gy - 0.03, gz), (90 * DEG, 0, 0))
    box((-0.002, -0.004, 0), (0.002, 0.05, 0.002), NEEDLE, "needle", parent=n)
    tube([(x1, (y0 + y1) / 2, 1.0), (x1 + 0.2, (y0 + y1) / 2, 1.0), (tx - 0.2, ty, 1.0),
          (tx - 0.31, ty, 1.0)], 0.02, GALV, "air_pipe")


def heat_pump():
    x0, x1, y0, y1, h = 0.15, 1.25, WALL_Y - 0.62, WALL_Y - 0.2, 1.35
    box((x0, y0, 0.12), (x1, y1, h), WHITE, "heat_pump", 0.02)
    for x in (x0 + 0.1, x1 - 0.1):
        box((x - 0.04, y0 - 0.02, 0.0), (x + 0.04, y1 + 0.02, 0.12), ANTHRACITE, "rail")
    cx, cz, r = (x0 + x1) / 2, 0.8, 0.4
    cyl((cx, y0 - 0.005, cz), r + 0.03, 0.01, ANTHRACITE, "Y", seg=64)
    for i in range(1, 6):
        ring = cyl((cx, y0 - 0.012, cz), r * i / 5, 0.006, GRILLE, "Y", seg=64)
        ring.scale = (1, 1, 1)
    box((cx - r, y0 - 0.016, cz - 0.006), (cx + r, y0 - 0.01, cz + 0.006), GRILLE, "grille_bar")
    box((cx - 0.006, y0 - 0.016, cz - r), (cx + 0.006, y0 - 0.01, cz + r), GRILLE, "grille_bar")
    cyl((cx, y0 + 0.2, cz), r + 0.01, 0.3, GRILLE, "Y", seg=64)   # dark duct behind the fan
    fan("HpFan", (cx, y0 + 0.04, cz), r * 0.95, 3, (90 * DEG, 0, 0))
    display("HpText", (cx, y0 - 0.01, 0.27), 0.42, 0.12)
    plate("HEAT PUMP 9 kW", (cx, y0 - 0.01, 1.25), 0.5, 0.08, 0.035)


def loft(profile, width, m, name, parent, taper=0.0, bevel=0.03):
    """Side profile (y, z), counter-clockwise, extruded across x. taper narrows the top."""
    bm = bmesh.new()
    zs = [z for _, z in profile]
    z0, z1 = min(zs), max(zs)
    sides = []
    for sx in (-1, 1):
        sides.append([bm.verts.new((sx * width / 2 * (1 - taper * (z - z0) / (z1 - z0)), y, z))
                      for y, z in profile])
    bm.faces.new(sides[0][::-1])
    bm.faces.new(sides[1])
    n = len(profile)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((sides[0][i], sides[0][j], sides[1][j], sides[1][i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=4, affect="EDGES",
                    profile=0.5, clamp_overlap=True)
    return mesh_obj(name, bm, m, parent)


def car(name, cx, paint):
    """Compact hatchback, 4.3 x 1.8 x 1.5 m, nose to the wall, charge port front left."""
    g = group(name, (cx, CAR_Y, 0))
    W = 1.8
    body = [(-2.15, 0.3), (2.15, 0.3), (2.15, 0.62), (2.02, 0.8), (1.25, 0.93), (-1.95, 1.0),
            (-2.14, 0.86)]
    loft(body, W, paint, "body", g, 0.0, 0.08)
    glass = [(-1.93, 0.98), (1.2, 0.93), (0.35, 1.4), (-1.5, 1.45)]
    loft(glass, W - 0.12, GLASS, "glasshouse", g, 0.18, 0.05)
    loft([(-1.55, 1.43), (0.3, 1.39), (0.25, 1.47), (-1.5, 1.5)], W - 0.34, paint, "roof", g, 0.0, 0.02)
    for sx in (-1, 1):
        for y in (-1.38, 1.33):
            cyl((sx * (W / 2 - 0.12), y, 0.33), 0.33, 0.22, TIRE, "X", 48, "tire", g)
            cyl((sx * (W / 2 - 0.005), y, 0.33), 0.22, 0.012, RIM, "X", 32, "rim", g)
        box((sx * 0.6 - 0.18, 2.1, 0.64), (sx * 0.6 + 0.16, 2.16, 0.73), LENS, "headlight", 0.02, g)
        box((sx * 0.68 - 0.13, -2.16, 0.74), (sx * 0.68 + 0.13, -2.1, 0.84), TAIL, "tail_light", 0.02, g)
        box((sx * (W / 2 + 0.06) - 0.04, 0.85, 0.95), (sx * (W / 2 + 0.06) + 0.04, 1.05, 1.03),
            paint, "mirror", 0.015, g)
    box((-W / 2 - 0.004, PORT_Y - CAR_Y - 0.06, 0.62), (-W / 2 + 0.02, PORT_Y - CAR_Y + 0.06, 0.72),
        WB_FACE, "charge_port", 0.01, g)
    return g


def wallbox(i, cx):
    """Wallbox on the wall in front of the car's left headlight, cable to the port."""
    x, z, y = cx - 0.8, 1.25, WALL_Y
    box((x - 0.13, y - 0.14, z - 0.2), (x + 0.13, y, z + 0.2), WB_BODY, "wallbox", 0.03)
    box((x - 0.1, y - 0.145, z - 0.08), (x + 0.1, y - 0.139, z + 0.15), WB_FACE, "wallbox_face", 0.01)
    box((x - 0.07, y - 0.15, z + 0.1), (x + 0.07, y - 0.143, z + 0.115), MATS["wb%d_led" % i], "Wb%dLed" % i, 0.003)
    display("Wb%dText" % i, (x, y - 0.146, z + 0.0), 0.16, 0.07)
    box((x - 0.24, y - 0.08, z - 0.1), (x - 0.16, y, z + 0.1), WB_FACE, "holster", 0.01)
    plate("WALLBOX %d  11 kW" % i, (x, y, z + 0.37), 0.42, 0.08, 0.034)
    px = cx - 0.9
    tube([(x, y - 0.07, z - 0.2), (x, y - 0.12, z - 0.5), (x - 0.05, y - 0.3, 0.12),
          (px - 0.15, y - 0.75, 0.03), (px - 0.2, PORT_Y + 0.25, 0.04), (px - 0.12, PORT_Y + 0.02, 0.35),
          (px - 0.03, PORT_Y, 0.67)], 0.014, MATS["wb%d_cable" % i], "Wb%dCable" % i)


def finish(m):
    p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    get = lambda k: p.inputs[k].default_value
    return {"name": m.name, "color": list(get("Base Color"))[:3], "metal": get("Metallic"),
            "rough": get("Roughness"), "coat": get("Coat Weight"), "glass": 0.0,
            "emit": list(get("Base Color"))[:3]}


def main():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    room()
    grid_cabinet()
    plc_cabinet()
    compressor()
    heat_pump()
    car("Car1", 3.1, CAR1)
    car("Car2", 5.85, CAR2)
    wallbox(1, 3.1)
    wallbox(2, 5.85)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    bpy.ops.export_scene.fbx(
        filepath=OUT, object_types={"EMPTY", "MESH", "OTHER"},
        apply_unit_scale=True, apply_scale_options="FBX_SCALE_ALL",
        axis_forward="-Z", axis_up="Y", bake_space_transform=True,
        mesh_smooth_type="FACE", add_leaf_bones=False, path_mode="STRIP")
    with open(OUT.replace(".fbx", ".materials.json"), "w") as f:
        json.dump({"materials": [finish(m) for m in sorted(MATS.values(), key=lambda m: m.name)],
                   "lamps": [{"name": k, "on": list(lin(on)), "off": list(lin(off)), "emit": e}
                             for k, (on, off, e) in sorted(LAMPS.items())]}, f, indent=1)
    print("Exported", OUT)


main()
