import cadquery as cq
arch = cq.Workplane("XZ").circle(19).circle(16).extrude(10, both=True)
arch = arch.intersect(cq.Workplane("XY").box(40, 20, 20, centered=(True, True, False)))
tabs = cq.Workplane("XY").pushPoints([(-25, 0), (25, 0)]).rect(18, 20).extrude(3)
r = arch.union(tabs)
r = r.cut(cq.Workplane("XY").pushPoints([(-26.5, 0), (26.5, 0)]).circle(2.75).extrude(3))
result = r
