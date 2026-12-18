import cadquery as cq
sad = cq.Workplane("XY").box(100, 8, 40, centered=(True, False, False))
sad = sad.cut(cq.Workplane("XY").cylinder(20, 30, direct=(0, 1, 0)).translate((0, 4, 40)))
r = sad.union(sad.translate((0, 192, 0)))
bars = cq.Workplane("XY").pushPoints([(-35, 100), (35, 100)]).rect(15, 200).extrude(8)
result = r.union(bars)
