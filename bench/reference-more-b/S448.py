import cadquery as cq
r = cq.Workplane("XY").box(120, 80, 10, centered=(True, True, False))
pocket = cq.Workplane("XY").workplane(offset=5).rect(100, 60).extrude(5).edges("|Z").fillet(8)
result = r.cut(pocket)
