import cadquery as cq
import math

result = cq.Workplane("XY").box(80, 40, 30, centered=(True, True, False)).union(
    cq.Workplane("YZ").center(0, 30).circle(20).extrude(40, both=True)).intersect(cq.Workplane("XY").box(90, 50, 60, centered=(True, True, False)))
