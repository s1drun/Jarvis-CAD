import cadquery as cq
import math

result = cq.Workplane("XY").box(80, 30, 8).faces(">Z").workplane().pushPoints([(-25, 0), (25, 0)]).cboreHole(6.6, 11, 6.4)
