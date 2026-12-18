import cadquery as cq
import math

k = cq.Workplane("XY").rect(25, 25).workplane(offset=25).circle(17.5).loft()
k = k.faces(">Z").edges().fillet(4)
result = k.cut(cq.Workplane("XY").circle(2).extrude(12))
