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
