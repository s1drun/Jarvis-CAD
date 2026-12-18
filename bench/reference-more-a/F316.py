import cadquery as cq
import math

base = cq.Workplane("XY").box(40, 30, 5, centered=(True, True, False))
ears = cq.Workplane("XY").pushPoints([(-10.5, 0), (10.5, 0)]).rect(5, 30).extrude(25)
r = base.union(ears)
r = r.cut(cq.Workplane("YZ").center(0, 17).circle(4).extrude(20, both=True))
result = r.cut(cq.Workplane("XY").pushPoints([(-17, 0), (17, 0)]).circle(2.75).extrude(5))
