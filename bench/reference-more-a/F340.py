import cadquery as cq
import math

c = cq.Workplane("XY").circle(10).extrude(30)
c = c.cut(cq.Workplane("XY").circle(4).extrude(15)).cut(cq.Workplane("XY").workplane(offset=15).circle(3).extrude(15))
result = c.cut(cq.Workplane("YZ").pushPoints([(0, 7.5), (0, 22.5)]).circle(1.25).extrude(11))
