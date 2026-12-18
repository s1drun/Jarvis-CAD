import cadquery as cq
import math

outer = cq.Workplane("XY").rect(60, 60).workplane(offset=90).circle(40).loft()
inner = cq.Workplane("XY").workplane(offset=3).rect(56, 56).workplane(offset=88).circle(38).loft()
result = outer.cut(inner)
