import cadquery as cq
import math

r = cq.Workplane("XY").circle(8).extrude(100)
result = r.union(cq.Workplane("XY").add(cq.Solid.makeCone(8, 0, 20, cq.Vector(0, 0, 100))))
