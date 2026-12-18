import cadquery as cq
import math

outer = cq.Workplane("XZ").center(0, 10).circle(13).extrude(7.5, both=True).union(
    cq.Workplane("XY").box(26, 15, 10, centered=(True, True, False)))
inner = cq.Workplane("XZ").center(0, 10).circle(10).extrude(8, both=True).union(
    cq.Workplane("XY").box(20, 16, 10, centered=(True, True, False)))
feet = cq.Workplane("XY").box(50, 15, 3, centered=(True, True, False))
outer = outer.intersect(cq.Workplane("XY").box(30, 20, 30, centered=(True, True, False)))
r = outer.union(feet).cut(inner)
result = r.cut(cq.Workplane("XY").pushPoints([(-19, 0), (19, 0)]).circle(2.25).extrude(3))
