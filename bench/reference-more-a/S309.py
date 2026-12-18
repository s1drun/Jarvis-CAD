import cadquery as cq
import math

result = cq.Workplane("XY").box(30, 30, 30).faces(">Z").workplane().cboreHole(6.5, 11, 6)
