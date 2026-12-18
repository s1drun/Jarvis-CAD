import cadquery as cq
import math

b = cq.Workplane("XY").box(60, 40, 20).edges("|X and >Y and >Z").chamfer(10)
result = b.cut(cq.Workplane("YZ").center(-5, -3).circle(4).extrude(40, both=True))
