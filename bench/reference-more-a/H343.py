import cadquery as cq
import math

def arc(width, z, r=30.0, t=2.5):
    a = width / 2 / r
    wp = cq.Workplane("XY").workplane(offset=z)
    return (wp.moveTo(r * math.sin(-a), -r * math.cos(-a)).threePointArc((0, -r), (r * math.sin(a), -r * math.cos(a)))
            .lineTo((r - t) * math.sin(a), -(r - t) * math.cos(a)).threePointArc((0, -(r - t)), ((r - t) * math.sin(-a), -(r - t) * math.cos(-a))).close())

w1 = arc(50, 0).val()
w2 = arc(30, 200).val()
result = cq.Workplane("XY").add(cq.Solid.makeLoft([w1, w2], True))
