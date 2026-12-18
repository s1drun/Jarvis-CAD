import cadquery as cq
import math

p = cq.Workplane("XY").box(160, 100, 10).faces(">Z").workplane().rect(130, 70, forConstruction=True).vertices().hole(10)
result = p.cut(cq.Workplane("XY").rect(60, 30).extrude(10, both=True))
