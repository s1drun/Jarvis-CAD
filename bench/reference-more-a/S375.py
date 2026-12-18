import cadquery as cq
import math

result = cq.Workplane("XY").box(60, 30, 20, centered=(True, True, False)).cut(cq.Workplane("YZ").center(0, 20).circle(8).extrude(35, both=True))
