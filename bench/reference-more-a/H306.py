import cadquery as cq
import math

disc = cq.Workplane("XZ").circle(25).extrude(-8)
post = cq.Workplane("XY").box(20, 30, 20).translate((0, 23, 0))
ring = cq.Workplane("XY").add(cq.Solid.makeTorus(70, 5, cq.Vector(0, 33, -65), cq.Vector(0, 1, 0)))
result = disc.union(post).union(ring)
