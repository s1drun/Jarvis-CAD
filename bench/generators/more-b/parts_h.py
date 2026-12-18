ITEMS = []


def P(id, text, exp, code, vol=None):
    ITEMS.append(dict(id=id, text=text, exp=exp, code=code, vol=vol))


NACA00 = '''
def naca00(t, chord, z, dx=0.0, n=40):
    pts = []
    for i in range(n + 1):
        x = (1 - math.cos(math.pi * i / n)) / 2
        yt = 5 * t * (0.2969 * math.sqrt(x) - 0.126 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3 - 0.1036 * x ** 4)
        pts.append((dx + x * chord, yt * chord))
    loop = pts[::-1] + [(x, -y) for x, y in pts[1:-1]]
    return cq.Workplane("XY").workplane(offset=z).spline(loop).close().wires().val()
'''

P("H401", "deep V hull for a rc speed boat, solid. 50cm long, 14cm wide, 7cm deep, flat transom at the back, V bottom about 20 degrees, the bow pointy and lifting up at the front",
  {"bbox_range": [[495, 505], [135, 146], [66, 73]], "volume": [1200000, 3700000]}, """
import cadquery as cq
import math


def section(x, half_deck, half_chine, chine_z, keel_z, deck_z=70):
    pts = [(x, 0, keel_z), (x, half_chine, chine_z), (x, half_deck, deck_z), (x, -half_deck, deck_z), (x, -half_chine, chine_z)]
    return cq.Wire.makePolygon([cq.Vector(*p) for p in pts], close=True)


t = math.tan(math.radians(20))
wires = [section(0, 70, 60, 60 * t, 0), section(200, 70, 60, 60 * t, 0), section(350, 62, 50, 50 * t + 4, 4),
         section(450, 38, 26, 26 * t + 18, 18), section(500, 1, 0.6, 62, 58)]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, True))
""")

P("H402", "one pontoon for my catamaran, solid. 40 cm long, 5cm wide and 6cm tall, round bottom, flat top, square cut at the back and the front comes to a point",
  {"bbox_range": [[398, 402], [49, 51.5], [59, 61]], "volume": [500000, 1150000]}, """
import cadquery as cq


def sec(x, w, bottom, top=60):
    r = w / 2
    wp = cq.Workplane("YZ").workplane(offset=x)
    return (wp.moveTo(-r, top).lineTo(-r, bottom + r).threePointArc((0, bottom), (r, bottom + r))
            .lineTo(r, top).close().wires().val())


wires = [sec(0, 50, 0), sec(250, 50, 0), sec(340, 34, 6), sec(385, 12, 20), sec(400, 1, 40)]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, True))
""")

P("H403", "tug boat hull, round all over like a bathtub, 30cm long, 11cm wide, 6cm deep, both ends round not pointy, hollow 2mm and open on top",
  {"bbox_range": [[298, 302], [108, 112], [59, 61]], "volume": [60000, 250000]}, """
import cadquery as cq
levels = [(0, 75, 15), (5, 100, 27), (20, 130, 43), (40, 145, 52), (60, 150, 55)]
wires = [cq.Workplane("XY").workplane(offset=z).ellipse(a, b).wires().val() for z, a, b in levels]
hull = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, False))
result = hull.faces(">Z").shell(-2)
""")

P("H404", "kayak model, 60cm long, 8cm wide, 5cm tall, pointy at both ends, smooth oval sections, hollow with 1.5mm walls, and a cockpit hole in the top about 15 x 6 cm in the middle",
  {"bbox_range": [[595, 602], [79, 81.5], [49, 51.5]], "volume": [40000, 200000]}, """
import cadquery as cq


def ring(x, a, b):
    return cq.Workplane("YZ").workplane(offset=x).ellipse(a, b).wires().val()


outer = cq.Solid.makeLoft([ring(0, 0.6, 0.4), ring(100, 26, 18), ring(300, 40, 25), ring(500, 26, 18), ring(600, 0.6, 0.4)], False)
inner = cq.Solid.makeLoft([ring(12, 0.6, 0.4), ring(100, 24.5, 16.5), ring(300, 38.5, 23.5), ring(500, 24.5, 16.5), ring(588, 0.6, 0.4)], False)
body = cq.Workplane("XY").add(outer).cut(cq.Workplane("XY").add(inner))
cockpit = cq.Workplane("XY").center(300, 0).ellipse(75, 30).extrude(40)
result = body.cut(cockpit)
""")

P("H405", "swept back wing for a jet model, symmetric NACA 0010. root chord 200, tip chord 100, 40 cm span, the leading edge swept back 25 degrees, solid",
  {"bbox_range": [[284, 290], [19, 21], [398, 402]]}, """
import cadquery as cq
import math
""" + NACA00 + """
off = 400 * math.tan(math.radians(25))
result = cq.Workplane("XY").add(cq.Solid.makeLoft([naca00(0.10, 200, 0), naca00(0.10, 100, 400, off)], True))
""")

P("H406", "wing panel NACA 2412, chord 150, 30cm long, with washout: the tip turned 3 degrees nose down compared to the root, twist around the quarter chord. solid",
  {"bbox_range": [[148, 152], [17, 29], [299, 301]]}, """
import cadquery as cq
import math


def naca4(m, p, t, chord, n=40):
    up, lo = [], []
    for i in range(n + 1):
        x = (1 - math.cos(math.pi * i / n)) / 2
        yt = 5 * t * (0.2969 * math.sqrt(x) - 0.126 * x - 0.3516 * x ** 2 + 0.2843 * x ** 3 - 0.1036 * x ** 4)
        if x < p:
            yc, dy = m / p ** 2 * (2 * p * x - x ** 2), 2 * m / p ** 2 * (p - x)
        else:
            yc, dy = m / (1 - p) ** 2 * (1 - 2 * p + 2 * p * x - x ** 2), 2 * m / (1 - p) ** 2 * (p - x)
        th = math.atan(dy)
        up.append(((x - yt * math.sin(th)) * chord, (yc + yt * math.cos(th)) * chord))
        lo.append(((x + yt * math.sin(th)) * chord, (yc - yt * math.cos(th)) * chord))
    return up[::-1] + lo[1:-1]


def wire(pts, z, deg):
    a = math.radians(deg)
    cx = 37.5
    rot = [(cx + (x - cx) * math.cos(a) - y * math.sin(a), (x - cx) * math.sin(a) + y * math.cos(a)) for x, y in pts]
    return cq.Workplane("XY").workplane(offset=z).spline(rot).close().wires().val()


pts = naca4(0.02, 0.4, 0.12, 150)
result = cq.Workplane("XY").add(cq.Solid.makeLoft([wire(pts, 0, 0), wire(pts, 300, -3)], True))
""")

P("H407", "vertical tail fin, symmetric NACA 0009. root chord 120, top chord 60, 150 tall, the trailing edge straight up and the leading edge swept",
  {"bbox_range": [[119, 121], [10.3, 11.2], [149, 151]]}, """
import cadquery as cq
import math
""" + NACA00 + """
result = cq.Workplane("XY").add(cq.Solid.makeLoft([naca00(0.09, 120, 0), naca00(0.09, 60, 150, 60)], True))
""")

P("H408", "2 blade propeller for my small rc boat, 50 diameter. hub 10 dia 12 long with a 3mm hole, the blades about 2mm thick, steep pitch at the root and flatter at the tip (twisted)",
  {"bbox_range": [[49, 51], [7, 14], [11.5, 14]], "holes": [{"d": 3, "count": 1, "tol": 0.15}]}, """
import cadquery as cq


def sec(r, chord, t, ang):
    return cq.Workplane("YZ").workplane(offset=r).transformed(rotate=(0, 0, ang)).rect(chord, t).wires().val()


blade = cq.Workplane("XY").add(cq.Solid.makeLoft([sec(4, 10, 2, 45), sec(15, 10, 1.8, 30), sec(25, 7, 1.4, 18)], False))
hub = cq.Workplane("XY").circle(5).extrude(6, both=True)
r = hub.union(blade).union(blade.rotate((0, 0, 0), (0, 0, 1), 180))
result = r.cut(cq.Workplane("XY").circle(1.5).extrude(10, both=True))
""")

P("H409", "duct for a 64mm EDF fan, inside 65, 2mm wall, 70 long, and at the intake end the lip curls outward round, radius about 5",
  {"bbox_range": [[83, 87], [83, 87], [69.5, 70.5]], "holes": [{"d": 65, "count": 1}]}, """
import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(32.5, 0).lineTo(32.5, 65).threePointArc((33.964, 68.536), (37.5, 70))
        .threePointArc((41.036, 68.536), (42.5, 65)).lineTo(40.5, 65).threePointArc((39.621, 67.121), (37.5, 68))
        .threePointArc((35.379, 67.121), (34.5, 65)).lineTo(34.5, 0).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""", 0.03)

P("H410", "nozzle for a rocket engine model, bell shape, 2mm wall: chamber part 30 inside and 20 long, squeezes to a throat 10 inside, then the bell opens to 40 inside at the exit. 80 long total",
  {"bbox_range": [[43, 45.5], [43, 45.5], [79.5, 80.5]]}, """
import cadquery as cq
inner = [(15, 0), (15, 20), (10, 28), (5, 35), (9, 45), (14, 58), (18, 70), (20, 80)]
outer = [(r + 2, z) for r, z in reversed(inner)]
prof = (cq.Workplane("XZ").moveTo(*inner[0]).spline(inner[1:], includeCurrent=True).lineTo(*outer[0])
        .spline(outer[1:], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""")

P("H411", "garden hose nozzle. first a grip part 30 dia and 25 long with 6 ribs on it 2 wide 2 high along the length, then a cone going from 25 down to 10 outside over 60, the last 5 mm a 3mm hole. inside 19 bore in the grip going down smooth to the small hole",
  {"bbox_range": [[33, 35], [30, 35], [84.5, 85.5]], "holes": [{"d": 19, "count": 1}, {"d": 3, "count": 1, "tol": 0.15}]}, """
import cadquery as cq
outer = cq.Workplane("XZ").polyline([(0, 0), (15, 0), (15, 25), (12.5, 25), (5, 85), (0, 85)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
ribs = cq.Workplane("XY").polarArray(16, 0, 360, 6).rect(2.5, 2).extrude(25)
inner = cq.Workplane("XZ").polyline([(0, -1), (9.5, -1), (9.5, 25), (3, 80), (1.5, 80), (1.5, 86), (0, 86)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
result = outer.union(ribs).cut(inner)
""")

P("H412", "vase with a hexagon shape, 80 across the corners, 200 tall, twisted 60 degrees from bottom to top. 2mm walls, 3mm bottom, open on top",
  {"bbox_range": [[79, 81], [79, 81], [199.5, 200.5]]}, """
import cadquery as cq
import math
outer = cq.Workplane("XY").polygon(6, 80).twistExtrude(200, 60)
d_in = 2 * (40 * math.cos(math.radians(30)) - 2) / math.cos(math.radians(30))
inner = cq.Workplane("XY").polygon(6, d_in).twistExtrude(200, 60)
inner = inner.intersect(cq.Workplane("XY").workplane(offset=3).rect(100, 100).extrude(200))
result = outer.cut(inner)
""", 0.04)

P("H413", "solid vase body for vase mode printing, star outline with 8 points, 120 across the points and 70 across the valleys at the bottom, 180 tall, at the top it is smaller, 80% size, and turned 45 degrees",
  {"bbox_range": [[110, 121], [110, 121], [179.5, 180.5]]}, """
import cadquery as cq
import math


def star(z, s, rot):
    pts = []
    for i in range(16):
        r = (60 if i % 2 == 0 else 35) * s
        a = math.radians(i * 22.5 + rot)
        pts.append(cq.Vector(r * math.cos(a), r * math.sin(a), z))
    return cq.Wire.makePolygon(pts, close=True)


result = cq.Workplane("XY").add(cq.Solid.makeLoft([star(0, 1, 0), star(90, 0.9, 22.5), star(180, 0.8, 45)], True))
""")

P("H414", "round vase 100 dia at the bottom, 150 tall, the side is wavy: it bulges out to 120 at about 50 high and comes in to 80 at the top. 2mm wall, flat bottom 3 thick, open top",
  {"bbox_range": [[118, 123], [118, 123], [149.5, 150.5]]}, """
import cadquery as cq
pts = [(50, 0), (57, 25), (60, 50), (55, 85), (45, 120), (40, 150)]
prof = cq.Workplane("XZ").moveTo(0, 0).lineTo(50, 0).spline(pts[1:], includeCurrent=True).lineTo(0, 150).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0)).faces(">Z").shell(-2)
""")

P("H415", "bike handlebar grip, 130 long, 32 dia, 22 hole all the way through, 4 finger grooves along it each about 14 wide and 2 deep, and a flange 38 dia 5 thick at the inner end",
  {"bbox": [38, 38, 130], "bbox_tol": 0.5, "holes": [{"d": 22, "count": 1}]}, """
import cadquery as cq
wp = cq.Workplane("XZ").moveTo(11, 0).lineTo(19, 0).lineTo(19, 5).lineTo(16, 5)
for zc in (30, 55, 80, 105):
    wp = wp.lineTo(16, zc - 7).threePointArc((14, zc), (16, zc + 7))
prof = wp.lineTo(16, 130).lineTo(11, 130).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""", 0.05)

P("H416", "handle for a file, egg like, 110 long, fat part 30 dia, 20 at the front where the file goes in, the back end round. 6mm hole 40 deep in the front",
  {"bbox_range": [[29, 31.5], [29, 31.5], [109, 111]], "holes": [{"d": 6, "count": 1}]}, """
import cadquery as cq
pts = [(10, 0), (12, 20), (14.5, 50), (15, 70), (13.5, 90), (9, 103), (4, 108.5)]
prof = cq.Workplane("XZ").moveTo(0, 0).lineTo(*pts[0]).spline(pts[1:], includeCurrent=True).threePointArc((1.5, 109.8), (0, 110)).close()
body = prof.revolve(360, (0, 0, 0), (0, 1, 0))
result = body.cut(cq.Workplane("XY").circle(3).extrude(40))
""")

P("H417", "hammer handle, oval section, 300 long. at the bottom end it swells to 35 x 26, just above that it is 30 x 22, and it gets thinner to 25 x 16 at the head end",
  {"bbox_range": [[34.5, 36], [25.5, 27], [299.5, 300.5]]}, """
import cadquery as cq
secs = [(0, 17.5, 13), (30, 15, 11), (180, 13.5, 9), (300, 12.5, 8)]
wires = [cq.Workplane("XY").workplane(offset=z).ellipse(a, b).wires().val() for z, a, b in secs]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(wires, False))
""")

P("H418", "compression spring for my 3d printed launcher: 15 outside diameter, 1.5mm wire, 8 turns, 40 long, ends not ground",
  {"bbox_range": [[14.5, 15.5], [14.5, 15.5], [38, 42]], "volume": [560, 650]}, """
import cadquery as cq
path = cq.Wire.makeHelix(5, 40, 6.75)
result = cq.Workplane("XZ").center(6.75, 0).circle(0.75).sweep(cq.Workplane("XY").add(path), isFrenet=True)
""")

P("H419", "spiral cable wrap, flat strip 6 wide 1 thick wound like a spring, 20 inside dia, pitch 12, about 100 long",
  {"bbox_range": [[21.5, 22.5], [21.5, 22.5], [99, 107]], "volume": [3000, 3700]}, """
import cadquery as cq
path = cq.Wire.makeHelix(12, 100, 10.5)
result = cq.Workplane("XZ").center(10.5, 0).rect(1, 6).sweep(cq.Workplane("XY").add(path), isFrenet=True)
""")

P("H420", "mudguard for the bike: a curved strip 50 wide 1.5 thick, bent on a 350 radius inside, going round 120 degrees, and both side edges turned down 8 mm toward the wheel",
  {"bbox_range": [[520, 615], [175, 355], [49.5, 50.5]]}, """
import cadquery as cq
pts = [(343.5, -25), (351.5, -25), (351.5, 25), (343.5, 25), (343.5, 23.5), (350, 23.5), (350, -23.5), (343.5, -23.5)]
result = cq.Workplane("XY").polyline(pts).close().revolve(120, (0, 0, 0), (0, 1, 0))
""", 0.02)

P("H421", "skateboard deck: 800 long and 210 wide seen from the top, nose and tail fully round, 10 thick. the middle 540 is flat and both ends kick up 20 degrees",
  {"bbox_range": [[799, 801], [209, 211], [54, 60]]}, """
import cadquery as cq
import math
a = math.radians(20)
k = 5 * math.tan(a / 2)
xt = 270 - 5 * math.sin(a) + k * math.cos(a)
xb = 270 + 5 * math.sin(a) - k * math.cos(a)
L = 160
end_t = (270 - 5 * math.sin(a) + L * math.cos(a), 5 * math.cos(a) + L * math.sin(a))
end_b = (270 + 5 * math.sin(a) + L * math.cos(a), -5 * math.cos(a) + L * math.sin(a))
pts = [(-end_b[0], end_b[1]), (-xb, -5), (xb, -5), end_b, end_t, (xt, 5), (-xt, 5), (-end_t[0], end_t[1])]
side = cq.Workplane("XZ").polyline(pts).close().extrude(110, both=True)
plan = cq.Workplane("XY").slot2D(800, 210).extrude(100, both=True)
result = side.intersect(plan)
""", 0.04)

P("H422", "fin for my surfboard. base 110 long, 115 tall, the back edge curves back like a dolphin fin, foil section about 8 thick at the base getting thinner to about 3 near the tip, solid",
  {"bbox_range": [[105, 118], [7.5, 8.6], [114.5, 115.5]]}, """
import cadquery as cq
import math
""" + NACA00 + """
secs = [naca00(8 / 110, 110, 0), naca00(0.08, 85, 40, 22), naca00(0.09, 55, 80, 48), naca00(0.15, 20, 115, 82)]
result = cq.Workplane("XY").add(cq.Solid.makeLoft(secs, False))
""")

P("H423", "kayak paddle blade, oval 45 by 18 cm, 4mm thick, a bit spooned so it curves about 2cm along the length",
  {"bbox_range": [[448, 451], [179, 181], [23, 25.5]]}, """
import cadquery as cq
R = (225 ** 2 + 20 ** 2) / 40
shell = cq.Workplane("XZ").center(0, R).circle(R + 4).circle(R).extrude(100, both=True)
plan = cq.Workplane("XY").ellipse(225, 90).extrude(60, both=True)
result = shell.intersect(plan)
""", 0.03)

P("H424", "frisbee, 27 cm across, 3 cm tall overall, the top a little domed, the rim rolled down round at the edge, 2mm wall, open underneath",
  {"bbox_range": [[269, 271], [269, 271], [29.5, 30.5]]}, """
import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(0, 30).spline([(70, 28.5), (122, 25)], includeCurrent=True)
        .threePointArc((132.2, 21), (135, 12)).lineTo(135, 0).lineTo(133, 0).lineTo(133, 12)
        .threePointArc((130.4, 19.6), (122, 23)).spline([(70, 26.5), (0, 28)], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""")

P("H425", "american football shape, solid, 28 cm long, 17 cm thick in the middle, pointed ends",
  {"bbox": [170, 170, 280], "bbox_tol": 1.0}, """
import cadquery as cq
prof = cq.Workplane("XZ").moveTo(0, -140).threePointArc((85, 0), (0, 140)).close()
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""")

P("H426", "round heatsink for a 50mm LED, base disc 50 dia 5 thick with a 6mm hole in the middle, and 16 straight radial fins on top, 1.5 thick and 30 tall, going from radius 8 out to the edge",
  {"bbox": [50, 50, 35], "bbox_tol": 0.5, "holes": [{"d": 6, "count": 1}]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(25).extrude(5)
fin = cq.Workplane("XY").box(17, 1.5, 30, centered=(False, True, False)).translate((8, 0, 5))
for i in range(16):
    r = r.union(fin.rotate((0, 0, 0), (0, 0, 1), i * 22.5))
r = r.intersect(cq.Workplane("XY").circle(25).extrude(40))
result = r.cut(cq.Workplane("XY").circle(3).extrude(40))
""", 0.02)

P("H427", "pin heatsink, base 40x40 3 thick, 7 by 7 round pins on top 15 tall, 3mm at the bottom tapering to 2 at the tip, spaced 5.5",
  {"bbox": [40, 40, 18], "bbox_tol": 0.5}, """
import cadquery as cq
r = cq.Workplane("XY").box(40, 40, 3, centered=(True, True, False))
pin = cq.Workplane("XZ").polyline([(0, 2.9), (1.5, 2.9), (1, 18), (0, 18)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
for i in range(7):
    for j in range(7):
        r = r.union(pin.translate((-16.5 + 5.5 * i, -16.5 + 5.5 * j, 0)))
result = r
""", 0.02)

P("H428", "flat bar 40 x 4, 120 long. first 30 stays flat, last 30 stays flat, the 60 in the middle twists a quarter turn so the two ends are 90 degrees to each other. a 6mm hole in each flat end",
  {"bbox_range": [[39.5, 40.5], [39.5, 40.5], [119.5, 120.5]], "holes": [{"d": 6, "count": 2}], "volume": [18000, 19500]}, """
import cadquery as cq
low = cq.Workplane("XY").rect(40, 4).extrude(30)
mid = cq.Workplane("XY").workplane(offset=30).rect(40, 4).twistExtrude(60, 90)
high = cq.Workplane("XY").workplane(offset=90).rect(4, 40).extrude(30)
r = low.union(mid).union(high)
r = r.cut(cq.Workplane("XY").cylinder(10, 3, direct=(0, 1, 0)).translate((0, 0, 15)))
r = r.cut(cq.Workplane("XY").cylinder(10, 3, direct=(1, 0, 0)).translate((0, 0, 105)))
result = r
""")

P("H429", "spout for a watering can: tube 15 outside 11 inside, it starts going straight up, bends over an arc of radius 150 for 40 degrees, then goes straight for 60 more",
  {"bbox_range": [[85, 89], [14.8, 15.2], [145, 149]]}, """
import cadquery as cq
path = cq.Workplane("XZ").moveTo(0, 0).threePointArc((9.046, 51.303), (35.093, 96.418)).lineTo(73.66, 142.38)
result = cq.Workplane("XY").circle(7.5).circle(5.5).sweep(path)
""", 0.02)

P("H430", "spoiler for my rc car. the wing is a curved plate, 60 chord, 2 thick, arched up 8mm in the middle, 200 wide, and on both ends an end plate 70 long 40 tall 2 thick",
  {"bbox_range": [[69.5, 70.5], [203.5, 204.5], [39.5, 40.5]]}, """
import cadquery as cq
wing = (cq.Workplane("XZ").moveTo(0, 0).threePointArc((30, 8), (60, 0)).lineTo(60, -2)
        .threePointArc((30, 6), (0, -2)).close().extrude(100, both=True))
plate = cq.Workplane("XY").box(70, 2, 40).translate((30, 101, -5))
result = wing.union(plate).union(plate.translate((0, -202, 0)))
""", 0.03)

P("H431", "nose cone for my rocket, tangent ogive shape, 40 dia at the base and 120 long, hollow with 1.5 wall, and a shoulder under it 38 outside, 30 long, so it fits in the tube, open at the bottom",
  {"bbox_range": [[39.5, 40.5], [39.5, 40.5], [149.5, 150.5]], "holes": [{"d": 35, "count": 1}]}, """
import cadquery as cq
import math
R, L = 20, 120
rho = (R * R + L * L) / (2 * R)
out = [(math.sqrt(rho ** 2 - z ** 2) - (rho - R), z) for z in range(0, 120, 10)]
prof = cq.Workplane("XZ").moveTo(0, 0).lineTo(*out[0]).spline(out[1:] + [(0, 120)], includeCurrent=True).close()
cone = prof.revolve(360, (0, 0, 0), (0, 1, 0))
inn = [(r - 1.5, z) for r, z in out if r > 3]
iprof = cq.Workplane("XZ").moveTo(0, -1).lineTo(inn[0][0], -1).spline(inn, includeCurrent=True).lineTo(0, inn[-1][1]).close()
body = cone.union(cq.Workplane("XY").workplane(offset=-30).circle(19).extrude(31))
body = body.cut(iprof.revolve(360, (0, 0, 0), (0, 1, 0)))
result = body.cut(cq.Workplane("XY").workplane(offset=-30).circle(17.5).extrude(30)).translate((0, 0, 30))
""")

P("H432", "Y splitter for the garden hose, all tubes 20 outside and 16 inside. straight inlet 50 long, then from its end two outlets 40 long going out at 45 degrees to the left and to the right",
  {"bbox_range": [[69, 72.5], [19.8, 20.2], [84, 87]], "holes": [{"d": 16, "count": 1, "at_least": True}]}, """
import cadquery as cq
import math


def tube(r, length, ang, start=0.0):
    a = math.radians(ang)
    d = cq.Vector(math.sin(a), 0, math.cos(a))
    p = cq.Vector(0, 0, 50) + d * start
    return cq.Workplane("XY").add(cq.Solid.makeCylinder(r, length, p, d))


outer = cq.Workplane("XY").circle(10).extrude(50).union(tube(10, 40, 45)).union(tube(10, 40, -45))
outer = outer.union(cq.Workplane("XY").sphere(10).translate((0, 0, 50)))
inner = cq.Workplane("XY").workplane(offset=-1).circle(8).extrude(51).union(tube(8, 41, 45)).union(tube(8, 41, -45))
inner = inner.union(cq.Workplane("XY").sphere(8).translate((0, 0, 50)))
result = outer.cut(inner)
""")

P("H433", "dome for an outdoor camera: half ball 100 outside, 2mm wall, and a flat flange round the bottom edge 120 dia, 3 thick",
  {"bbox": [120, 120, 50], "bbox_tol": 0.5}, """
import cadquery as cq
dome = cq.Workplane("XY").sphere(50).cut(cq.Workplane("XY").sphere(48))
dome = dome.intersect(cq.Workplane("XY").box(110, 110, 60, centered=(True, True, False)))
flange = cq.Workplane("XY").circle(60).circle(48).extrude(3)
result = dome.union(flange)
""", 0.02)

P("H434", "tube 30 outside 26 inside, 60 long, with a square ridge about 2 x 2 going round the outside in a spiral, pitch 8, like a coarse thread",
  {"bbox_range": [[33.5, 34.5], [33.5, 34.5], [59.5, 61]], "holes": [{"d": 26, "count": 1}]}, """
import cadquery as cq
tube = cq.Workplane("XY").circle(15).circle(13).extrude(60)
path = cq.Wire.makeHelix(8, 54, 15.75)
ridge = cq.Workplane("XZ").center(15.75, 0).rect(2.5, 2).sweep(cq.Workplane("XY").add(path), isFrenet=True)
result = tube.union(ridge.translate((0, 0, 3)))
""")

P("H435", "spiral staircase for the doll house: centre pole 10 dia 150 tall, 12 steps 40 long from the middle, 15 wide and 3 thick, each step turned 30 degrees more and 12 higher than the one before",
  {"bbox_range": [[79, 82], [79, 82], [149.5, 150.5]]}, """
import cadquery as cq
r = cq.Workplane("XY").circle(5).extrude(150)
step = cq.Workplane("XY").box(40, 15, 3, centered=(False, True, False))
for i in range(12):
    r = r.union(step.translate((0, 0, 12 * (i + 1) - 3)).rotate((0, 0, 0), (0, 0, 1), 30 * i))
result = r
""", 0.04)

P("H436", "crevice nozzle for the shop vac: round 35 outside at the hose end, going smooth to a flat slot 40 x 8 at the other end, 150 long, 2mm walls, open both ends",
  {"bbox_range": [[39.5, 40.5], [34.5, 35.5], [149.5, 150.5]]}, """
import cadquery as cq
outer = cq.Workplane("XY").circle(17.5).workplane(offset=150).rect(40, 8).loft()
inner = cq.Workplane("XY").circle(15.5).workplane(offset=150).rect(36, 4).loft()
result = outer.cut(inner)
""")

P("H437", "mushroom knob for the garden gate: stem 20 dia 30 long, a cap on top 50 dia and 20 tall, round domed top, a 5mm round where the stem meets the cap, and a 5mm hole 20 deep in the bottom of the stem",
  {"bbox": [50, 50, 50], "bbox_tol": 0.6, "holes": [{"d": 5, "count": 1}]}, """
import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(10, 0).lineTo(10, 25).threePointArc((11.464, 28.536), (15, 30))
        .lineTo(25, 30).threePointArc((18.12, 42.49), (0, 50)).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0)).cut(cq.Workplane("XY").circle(2.5).extrude(20))
""")

P("H438", "fuselage pod for a small rc glider, round body 250 long, max 50 dia about 75 from the nose, round nose, tapering to 10 dia at the tail end which is open, hollow 1.5 wall",
  {"bbox_range": [[49.5, 51], [49.5, 51], [249.5, 250.5]]}, """
import cadquery as cq
pts = [(12, 6), (20, 20), (24.5, 45), (25, 75), (22, 130), (14, 200), (5, 250)]
prof = cq.Workplane("XZ").moveTo(0, 0).spline(pts, includeCurrent=True).lineTo(0, 250).close()
body = prof.revolve(360, (0, 0, 0), (0, 1, 0))
ipts = [(10.5, 7.5), (18.5, 21), (23, 45), (23.5, 75), (20.5, 130), (12.5, 200), (3.5, 250), (3.4, 252)]
iprof = cq.Workplane("XZ").moveTo(0, 1.5).spline(ipts, includeCurrent=True).lineTo(0, 252).close()
result = body.cut(iprof.revolve(360, (0, 0, 0), (0, 1, 0)))
""")

P("H439", "bell mouth intake for a fan: 80 inside at the throat, straight for 20, then flares out with a 20 radius to 120 across, 2mm thick",
  {"bbox": [120, 120, 40], "bbox_tol": 0.5, "holes": [{"d": 80, "count": 1}]}, """
import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(40, 0).lineTo(40, 20).threePointArc((45.858, 34.142), (60, 40)).lineTo(60, 38)
        .threePointArc((47.272, 32.728), (42, 20)).lineTo(42, 0).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""", 0.02)

P("H440", "venturi tube 100 long, 30 inside at both ends, smoothly narrowing to 15 inside at the throat 40 from the inlet, 2mm wall",
  {"bbox_range": [[33.5, 35.5], [33.5, 35.5], [99.5, 100.5]]}, """
import cadquery as cq
inner = [(15, 0), (13, 15), (9, 32), (7.5, 40), (9, 55), (12, 75), (15, 100)]
outer = [(r + 2, z) for r, z in reversed(inner)]
prof = (cq.Workplane("XZ").moveTo(*inner[0]).spline(inner[1:], includeCurrent=True).lineTo(*outer[0])
        .spline(outer[1:], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""")

P("H441", "plant pot that is square at the bottom 100x100 and round on top 150 across, 130 tall, 2.5 wall, 4mm bottom with 5 drain holes 8mm, one in the middle and 4 around it 25 out",
  {"bbox_range": [[149.5, 150.5], [149.5, 150.5], [129.5, 130.5]], "holes": [{"d": 8, "count": 5}]}, """
import cadquery as cq
outer = cq.Workplane("XY").rect(100, 100).workplane(offset=130).circle(75).loft()
inner = cq.Workplane("XY").workplane(offset=4).rect(95.5, 95.5).workplane(offset=126).circle(72.5).loft()
r = outer.cut(inner)
r = r.cut(cq.Workplane("XY").pushPoints([(0, 0), (25, 0), (-25, 0), (0, 25), (0, -25)]).circle(4).extrude(4))
result = r
""")

P("H442", "bird bath: a shallow bowl 300 across and 50 deep, the bowl shaped like part of a ball, 4mm thick, sitting on a pedestal tube 60 outside, 4 wall, 200 tall",
  {"bbox_range": [[299, 301], [299, 301], [249, 251]], "holes": [{"d": 52, "count": 1}]}, """
import cadquery as cq
R = (150 ** 2 + 50 ** 2) / 100
bowl = cq.Workplane("XY").sphere(R).translate((0, 0, R)).intersect(cq.Workplane("XY").rect(320, 320).extrude(50))
bowl = bowl.cut(cq.Workplane("XY").sphere(R - 4).translate((0, 0, R)))
post = cq.Workplane("XY").workplane(offset=-200).circle(30).circle(26).extrude(203)
result = bowl.union(post)
""", 0.03)

P("H443", "stepping stone shaped like a leaf, the outline is two arcs meeting in points at the ends, 40 cm long, 20 cm wide, 4 cm thick, the top edge rounded about 5mm",
  {"bbox_range": [[398, 401], [199, 201], [39.5, 40.5]]}, """
import cadquery as cq
R = 250
a = cq.Workplane("XY").center(0, -150).circle(R).extrude(40)
b = cq.Workplane("XY").center(0, 150).circle(R).extrude(40)
leaf = a.intersect(b)
result = leaf.faces(">Z").edges().fillet(5)
""", 0.04)

P("H444", "spiral support for tomatoes, a rod 8mm thick wound in a coil, 60 dia measured to the middle of the rod, pitch 100, 600 tall",
  {"bbox_range": [[67, 69], [67, 69], [598, 610]]}, """
import cadquery as cq
path = cq.Wire.makeHelix(100, 600, 30)
result = cq.Workplane("XZ").center(30, 0).circle(4).sweep(cq.Workplane("XY").add(path), isFrenet=True)
""")

P("H445", "boomerang, two arms 250 long each with round ends, 50 wide, 6 thick, the arms at 100 degrees to each other, all the edges rounded",
  {"bbox_range": [[300, 380], [150, 220], [5.9, 6.1]]}, """
import cadquery as cq
arm = cq.Workplane("XY").center(100, 0).slot2D(250, 50).extrude(6)
r = arm.rotate((0, 0, 0), (0, 0, 1), 40).union(arm.rotate((0, 0, 0), (0, 0, 1), 140))
result = r.edges().fillet(2.5)
""")

P("H446", "kettlebell for my garage gym model: ball 160 dia with the bottom cut flat 20 mm, and a round handle on top 30 thick, 130 wide on the outside, the top of the handle 230 from the floor",
  {"bbox_range": [[159.5, 160.5], [159.5, 160.5], [229.5, 230.5]]}, """
import cadquery as cq
ball = cq.Workplane("XY").sphere(80).translate((0, 0, 60)).intersect(cq.Workplane("XY").rect(200, 200).extrude(200))
torus = cq.Workplane("XY").add(cq.Solid.makeTorus(50, 15, cq.Vector(0, 0, 165), cq.Vector(0, 1, 0)))
arch = torus.intersect(cq.Workplane("XY").workplane(offset=165).rect(200, 200).extrude(100))
legs = cq.Workplane("XY").workplane(offset=110).pushPoints([(-50, 0), (50, 0)]).circle(15).extrude(55)
result = ball.union(legs).union(arch)
""")

P("H447", "trophy cup: round foot 60 dia 8 thick, a stem 15 dia 60 tall, then the cup on top, 80 across at the rim, about 70 deep, curved bowl shape, 2mm wall, 140 tall in total",
  {"bbox_range": [[79.5, 81], [79.5, 81], [139.5, 140.5]]}, """
import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(30, 0).lineTo(30, 8).lineTo(7.5, 8).lineTo(7.5, 68)
        .spline([(25, 80), (36, 100), (40, 125), (40, 140)], includeCurrent=True).lineTo(0, 140).close())
body = prof.revolve(360, (0, 0, 0), (0, 1, 0))
cav = (cq.Workplane("XZ").moveTo(0, 72).spline([(23, 82), (34, 101), (38, 125), (38, 141)], includeCurrent=True)
       .lineTo(0, 141).close().revolve(360, (0, 0, 0), (0, 1, 0)))
result = body.cut(cav)
""")

P("H448", "tyre for my rc truck, 80 outside, 50 inside, 35 wide, the outer corners rounded 8, and 20 grooves across the tread, 3 wide 2 deep",
  {"bbox": [80, 80, 35], "bbox_tol": 0.5, "holes": [{"d": 50, "count": 1}]}, """
import cadquery as cq
tyre = cq.Workplane("XY").circle(40).circle(25).extrude(35).edges(cq.selectors.RadiusNthSelector(1)).fillet(8)
groove = cq.Workplane("XY").box(4, 3, 40, centered=(False, True, False)).translate((38, 0, -2))
for i in range(20):
    tyre = tyre.cut(groove.rotate((0, 0, 0), (0, 0, 1), i * 18))
result = tyre
""", 0.03)

P("H449", "lamp shade looking like folded paper, 24 sharp ribs around, 150 across at the bottom and 100 across at the top, 120 tall, about 1mm thick, open top and bottom",
  {"bbox_range": [[146, 151], [146, 151], [119.5, 120.5]]}, """
import cadquery as cq
import math


def star(z, ro, ri):
    pts = []
    for i in range(48):
        r = ro if i % 2 == 0 else ri
        a = math.radians(i * 7.5)
        pts.append(cq.Vector(r * math.cos(a), r * math.sin(a), z))
    return cq.Wire.makePolygon(pts, close=True)


outer = cq.Solid.makeLoft([star(0, 75, 69), star(120, 50, 46)], True)
inner = cq.Solid.makeLoft([star(0, 73.6, 67.8), star(120, 48.6, 44.8)], True)
result = cq.Workplane("XY").add(outer).cut(cq.Workplane("XY").add(inner))
""")

P("H450", "U hook bent from 3mm wire: one leg 50 long, the other 40, joined by a half circle bend, the bend radius 10 to the middle of the wire",
  {"bbox_range": [[22.5, 23.5], [2.9, 3.1], [58, 64]], "volume": [800, 920]}, """
import cadquery as cq
path = cq.Workplane("XZ").moveTo(-10, 50).lineTo(-10, 0).threePointArc((0, -10), (10, 0)).lineTo(10, 40)
result = cq.Workplane("XY", origin=(-10, 0, 50)).circle(1.5).sweep(path, transition="round")
""")

P("H451", "tower shaped like a 5 point star, points on a 50 circle and the inner corners on a 20 circle, 100 tall, twisted 72 degrees from bottom to top",
  {"bbox_range": [[45, 50.5], [45, 50.5], [99.5, 100.5]]}, """
import cadquery as cq
import math
pts = []
for i in range(10):
    r = 25 if i % 2 == 0 else 10
    a = math.radians(90 + i * 36)
    pts.append((r * math.cos(a), r * math.sin(a)))
result = cq.Workplane("XY").polyline(pts).close().twistExtrude(100, 72)
""", 0.04)

P("H452", "little anchor for my rc boat: shank a 6mm rod 80 long, a ring on top 15 outside made of 3mm, and at the bottom curved arms, a half circle 60 wide from 6mm rod, with a cone point 10 dia 12 long on each arm end pointing up",
  {"bbox_range": [[69, 71], [9.5, 10.5], [90, 97]]}, """
import cadquery as cq
shank = cq.Workplane("XY").circle(3).extrude(80)
ring = cq.Workplane("XY").add(cq.Solid.makeTorus(6, 1.5, cq.Vector(0, 0, 86), cq.Vector(0, 1, 0)))
arms = cq.Workplane("XY").add(cq.Solid.makeTorus(30, 3, cq.Vector(0, 0, 30), cq.Vector(0, 1, 0)))
arms = arms.intersect(cq.Workplane("XY").workplane(offset=-10).rect(100, 20).extrude(40))
cone = cq.Workplane("XZ").polyline([(0, 0), (5, 0), (0, 12)]).close().revolve(360, (0, 0, 0), (0, 1, 0))
result = shank.union(ring).union(arms).union(cone.translate((-30, 0, 30))).union(cone.translate((30, 0, 30)))
""")

P("H453", "canopy for my rc plane, like a stretched bubble: 150 long, 50 wide, 35 high, smooth and pointed a bit at both ends, 1mm wall, open on the bottom",
  {"bbox_range": [[148, 151], [49, 51.5], [34.5, 36.5]]}, """
import cadquery as cq


def ring(x, a, b):
    return cq.Workplane("YZ").workplane(offset=x).ellipse(a, b).wires().val()


outer = cq.Solid.makeLoft([ring(0, 0.5, 0.5), ring(30, 20, 28), ring(70, 25, 35), ring(120, 20, 25), ring(150, 0.5, 0.5)], False)
inner = cq.Solid.makeLoft([ring(4, 0.5, 0.5), ring(30, 19, 27), ring(70, 24, 34), ring(120, 19, 24), ring(146, 0.5, 0.5)], False)
top = cq.Workplane("XY").rect(400, 100, centered=(False, True)).extrude(40)
result = cq.Workplane("XY").add(outer).intersect(top).cut(cq.Workplane("XY").add(inner))
""")

P("H454", "hatch cover for my rc boat deck: rectangle 120 x 80, top domed like part of a ball so the middle is 15 higher than the corners, the sides go 5 down at the corners, all 2mm thick and open underneath",
  {"bbox_range": [[119.5, 120.5], [79.5, 80.5], [19.5, 20.5]]}, """
import cadquery as cq
import math
d = math.hypot(60, 40)
R = (d * d + 15 * 15) / 30
body = cq.Workplane("XY").box(120, 80, 20, centered=(True, True, False)).intersect(cq.Workplane("XY").sphere(R).translate((0, 0, 20 - R)))
result = body.faces("<Z").shell(-2)
""")

P("H455", "port tube for a speaker box, 50 inside in the middle, 120 long, 3mm wall, both ends flared out round with a 15 radius so the ends are 80 inside",
  {"bbox": [80, 80, 120], "bbox_tol": 0.5, "holes": [{"d": 50, "count": 1}]}, """
import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(25, 15).lineTo(25, 105).threePointArc((29.393, 115.607), (40, 120)).lineTo(40, 117)
        .threePointArc((31.515, 113.485), (28, 105)).lineTo(28, 15).threePointArc((31.515, 6.515), (40, 3)).lineTo(40, 0)
        .threePointArc((29.393, 4.393), (25, 15)).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""", 0.02)

P("H456", "gooseneck shape for a lamp, tube 8 outside 5 inside: 20 straight up, then a 90 degree bend radius 50, then a 90 degree bend the other way radius 50 so it points up again, then 20 straight",
  {"bbox_range": [[107, 109], [7.8, 8.2], [139.5, 140.5]]}, """
import cadquery as cq
path = (cq.Workplane("XZ").moveTo(0, 0).lineTo(0, 20).threePointArc((14.645, 55.355), (50, 70))
        .threePointArc((85.355, 84.645), (100, 120)).lineTo(100, 140))
result = cq.Workplane("XY").circle(4).circle(2.5).sweep(path)
""", 0.02)

P("H457", "conical spring, 1.5 wire, 30 outside at the bottom getting smaller to 10 outside at the top, 5 turns, 25 tall",
  {"bbox_range": [[28.5, 31], [27, 31], [24, 27.5]]}, """
import cadquery as cq
import math
ang = -math.degrees(math.atan(10 / 25))
path = cq.Wire.makeHelix(5, 25, 14.25, angle=ang)
result = cq.Workplane("XZ").center(14.25, 0).circle(0.75).sweep(cq.Workplane("XY").add(path), isFrenet=True)
""")

P("H458", "exhaust for my nitro rc car, pipe 12 outside 10 inside: goes up 15, bends 90 degrees with radius 25, then a cone getting bigger to 25 outside over 40, then straight 25 dia for 60, end open, 1mm wall all over",
  {"bbox_range": [[130, 132], [24.8, 25.2], [52, 53]], "holes": [{"d": 23, "count": 1}]}, """
import cadquery as cq
path = cq.Workplane("XZ").moveTo(0, 0).lineTo(0, 15).threePointArc((7.322, 32.678), (25, 40))
outer = cq.Workplane("XY").circle(6).sweep(path)
outer = outer.union(cq.Workplane("YZ").workplane(offset=25).center(0, 40).circle(6).workplane(offset=40).circle(12.5).loft())
outer = outer.union(cq.Workplane("YZ").workplane(offset=65).center(0, 40).circle(12.5).extrude(60))
ipath = cq.Workplane("XZ").moveTo(0, -1).lineTo(0, 15).threePointArc((7.322, 32.678), (25, 40))
inner = cq.Workplane("XY", origin=(0, 0, -1)).circle(5).sweep(ipath)
inner = inner.union(cq.Workplane("YZ").workplane(offset=25).center(0, 40).circle(5).workplane(offset=40).circle(11.5).loft())
inner = inner.union(cq.Workplane("YZ").workplane(offset=65).center(0, 40).circle(11.5).extrude(61))
result = outer.cut(inner)
""")

P("H459", "pull handle for the garage door: a round bar 25 thick bent into a D, legs 150 apart centre to centre sticking out 60, the corners bent with 20 radius, and a round pad 40 dia 5 thick at the end of each leg to screw on",
  {"bbox_range": [[189, 191], [39.5, 40.5], [77, 78]]}, """
import cadquery as cq
path = (cq.Workplane("XZ").moveTo(-75, 0).lineTo(-75, 40).threePointArc((-69.142, 54.142), (-55, 60)).lineTo(55, 60)
        .threePointArc((69.142, 54.142), (75, 40)).lineTo(75, 0))
bar = cq.Workplane("XY", origin=(-75, 0, 0)).circle(12.5).sweep(path)
pads = cq.Workplane("XY").workplane(offset=-5).pushPoints([(-75, 0), (75, 0)]).circle(20).extrude(5)
result = bar.union(pads)
""", 0.02)

P("H460", "fuel tank for my rc boat, capsule shape 40 dia and 100 long with round ends, hollow with 2mm wall, and a little tube on one end 6 outside 3 inside, 10 long",
  {"bbox": [40, 40, 110], "bbox_tol": 0.5, "holes": [{"d": 3, "count": 1, "tol": 0.15}]}, """
import cadquery as cq


def capsule(r):
    c = cq.Workplane("XY").workplane(offset=20).circle(r).extrude(60)
    return c.union(cq.Workplane("XY").sphere(r).translate((0, 0, 20))).union(cq.Workplane("XY").sphere(r).translate((0, 0, 80)))


r = capsule(20).union(cq.Workplane("XY").workplane(offset=95).circle(3).extrude(15))
r = r.cut(capsule(18)).cut(cq.Workplane("XY").workplane(offset=90).circle(1.5).extrude(20))
result = r
""", 0.02)

P("H461", "discus, 22 cm across, 45 mm thick in the middle and 12 at the rim, the faces curved and the rim round",
  {"bbox_range": [[219.5, 220.5], [219.5, 220.5], [44.5, 46]]}, """
import cadquery as cq
prof = (cq.Workplane("XZ").moveTo(0, 22.5).spline([(50, 17), (104, 6)], includeCurrent=True)
        .threePointArc((110, 0), (104, -6)).spline([(50, -17), (0, -22.5)], includeCurrent=True).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0))
""")

P("H462", "water bottle for the bike, 74 dia, 230 tall, with a waist in the middle going in to 66, shoulder at the top going to a neck 40 dia, hollow 1.5 wall, open at the neck",
  {"bbox_range": [[73.5, 75.5], [73.5, 75.5], [229.5, 230.5]]}, """
import cadquery as cq
pts = [(36.2, 60), (34, 90), (33, 115), (34.2, 145), (36.6, 175), (37, 185)]
prof = (cq.Workplane("XZ").moveTo(0, 0).lineTo(34, 0).lineTo(37, 3).lineTo(37, 30).spline(pts, tangents=[(0, 1), (0, 1)], includeCurrent=True)
        .spline([(33, 203), (24, 213), (20, 220)], tangents=[(0, 1), (0, 1)], includeCurrent=True).lineTo(20, 230).lineTo(0, 230).close())
result = prof.revolve(360, (0, 0, 0), (0, 1, 0)).faces(">Z").shell(-1.5)
""")

P("H463", "skateboard wheel, 54 dia 32 wide, the outer edges rounded 8, bearing seats 22 dia 7 deep on both sides and an 8mm hole through the middle",
  {"bbox": [54, 54, 32], "bbox_tol": 0.5, "holes": [{"d": 8, "count": 1}]}, """
import cadquery as cq
w = cq.Workplane("XY").circle(27).extrude(32).edges().fillet(8)
w = w.cut(cq.Workplane("XY").circle(11).extrude(7)).cut(cq.Workplane("XY").workplane(offset=25).circle(11).extrude(7))
result = w.cut(cq.Workplane("XY").circle(4).extrude(32))
""", 0.02)

P("H464", "part cooling duct for my printer: starts as a 20 x 15 rectangle under the blower, curves down and out 90 degrees on about a 30 radius, and ends in a flat slot 15 x 4 pointing sideways. 1mm walls, open both ends",
  {"bbox_range": [[38, 42.5], [14.8, 15.5], [30, 34]]}, """
import cadquery as cq
import math


def sec(deg, radial, width):
    t = math.radians(deg)
    c = cq.Vector(30 - 30 * math.cos(t), 0, -30 * math.sin(t))
    rd = cq.Vector(-math.cos(t), 0, -math.sin(t))
    y = cq.Vector(0, 1, 0)
    pts = [c + rd * (sr * radial / 2) + y * (sy * width / 2) for sr, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
    return cq.Wire.makePolygon(pts, close=True)


outer = cq.Solid.makeLoft([sec(0, 20, 15), sec(45, 12, 15), sec(90, 4, 15)], False)
inner = cq.Solid.makeLoft([sec(0, 18, 13), sec(45, 10, 13), sec(90, 2, 13)], False)
result = cq.Workplane("XY").add(outer).cut(cq.Workplane("XY").add(inner))
""")

P("H465", "fishing lure body like a small fish, 8cm long, oval section, max 20 tall and 12 wide about a third back from the nose, round nose, pointy tail, and a 2mm hole across near the nose for the split ring",
  {"bbox_range": [[77, 81], [11.5, 12.8], [19.5, 21]], "holes": [{"d": 2, "count": 1, "tol": 0.15}]}, """
import cadquery as cq


def ring(x, a, b):
    return cq.Workplane("YZ").workplane(offset=x).ellipse(a, b).wires().val()


body = cq.Solid.makeLoft([ring(0, 0.8, 1.2), ring(2, 3, 4.5), ring(10, 5.2, 8.5), ring(27, 6, 10), ring(55, 3.8, 6), ring(80, 0.3, 0.4)], False)
result = cq.Workplane("XY").add(body).cut(cq.Workplane("XY").cylinder(20, 1, direct=(0, 1, 0)).translate((6, 0, 0)))
""")
