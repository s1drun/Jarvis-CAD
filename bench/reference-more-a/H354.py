import cadquery as cq
import math

plate = cq.Workplane("XY").circle(20).extrude(5)
secs = []
n = 6
for i in range(n + 1):
    t = i / n
    ang = t * math.pi / 2
    r = 8 - 3 * t
    cx, cz = 40 * (1 - math.cos(ang)), 4 + 55 * math.sin(ang)
    pl = cq.Plane(origin=(cx, 0, cz), xDir=(0, 1, 0), normal=(math.sin(ang), 0, math.cos(ang)))
    secs.append(cq.Workplane(pl).circle(r).val())
secs = []
arm = cq.Workplane("XY")
path = cq.Workplane("XZ").moveTo(0, 4).threePointArc((40 - 40 * math.cos(math.pi / 4), 4 + 55 * math.sin(math.pi / 4)), (40, 59))
for i in range(n + 1):
    t = i / n
    ang = t * math.pi / 2
    p = cq.Vector(40 * (1 - math.cos(ang)), 0, 4 + 55 * math.sin(ang))
    secs.append(p)
wires = []
for i in range(n + 1):
    t = i / n
    th = t * math.pi / 2
    cx, cz = 40 - 40 * math.cos(th), 4 + 40 * math.sin(th)
    nrm = (math.sin(th), 0, math.cos(th))
    wires.append(cq.Workplane(cq.Plane(origin=(cx, 0, cz), xDir=(0, 1, 0), normal=nrm)).circle(8 - 3 * t).val())
arm = cq.Workplane("XY").add(cq.Solid.makeLoft(wires))
knob = cq.Workplane("XY").sphere(7).translate((40, 0, 44))
r = plate.union(arm).union(knob)
result = r.rotate((0, 0, 0), (0, 1, 0), -90)
