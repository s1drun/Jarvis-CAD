import cadquery as cq
import math

result = cq.Workplane("XY").box(120, 40, 6).cut(cq.Workplane("XY").center(-40, 0).circle(15).extrude(6, both=True)).cut(
    cq.Workplane("XY").center(40, 0).circle(7.5).extrude(6, both=True))
