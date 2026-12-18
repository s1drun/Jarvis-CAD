import cadquery as cq
import math

c30 = math.cos(math.radians(30))
outer = cq.Workplane("XY").polygon(6, 70).twistExtrude(100, 60)
inner = (cq.Workplane("XY").workplane(offset=4).transformed(rotate=(0, 0, 2.4))
         .polygon(6, 70 - 2 * 3 / c30).twistExtrude(96.5, 57.9))
result = outer.cut(inner)
