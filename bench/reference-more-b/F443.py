import cadquery as cq
r = cq.Workplane("XY").box(70, 30, 15, centered=(True, True, False))
r = r.cut(cq.Workplane("XY").workplane(offset=5).pushPoints([(-25 + 10 * i, 0) for i in range(6)]).rect(2.5, 26).extrude(10))
result = r
