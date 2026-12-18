import cadquery as cq
import math

result = cq.Workplane("XY").box(80, 40, 30).faces(">Z").workplane().rect(60, 20, forConstruction=True).vertices().hole(8, 15)
