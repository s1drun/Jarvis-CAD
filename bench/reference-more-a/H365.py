import cadquery as cq
import math

def lobed(rm, amp, z, off=0.0):
    pts = []
    for i in range(48):
        a = 2 * math.pi * i / 48
        r = rm + amp * math.cos(8 * a) - off
        pts.append(cq.Vector(r * math.cos(a), r * math.sin(a), z))
    return cq.Wire.makePolygon(pts, close=True)

def lobed_s(rm, amp, z, off=0.0):
    pts = []
    for i in range(48):
        a = 2 * math.pi * i / 48
        r = rm + amp * math.cos(8 * a) - off
        pts.append(cq.Vector(r * math.cos(a), r * math.sin(a), z))
    return cq.Workplane("XY").spline([(p.x, p.y) for p in pts], periodic=True).val().translate(cq.Vector(0, 0, z))

outer = cq.Solid.makeLoft([cq.Wire.assembleEdges([lobed_s(92, 8, 0)]), cq.Wire.assembleEdges([lobed_s(55, 5, 150)])])
inner = cq.Solid.makeLoft([cq.Wire.assembleEdges([lobed_s(92, 8, -1, 2.1)]), cq.Wire.assembleEdges([lobed_s(55, 5, 151, 2.1)])])
result = cq.Workplane("XY").add(outer).cut(cq.Workplane("XY").add(inner))
