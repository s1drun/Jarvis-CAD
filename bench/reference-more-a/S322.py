import cadquery as cq
import math

result = cq.Workplane("XY").rect(20, 20).extrude(70).faces(">Z").workplane().rect(20, 20).workplane(offset=30).rect(10, 10).loft()
