import cadquery as cq
import math

t = cq.Workplane("XY").polygon(3, 2 * 60 / math.sqrt(3)).twistExtrude(80, 120)
result = t.cut(cq.Workplane("XY").workplane(offset=65).circle(11).extrude(15))
