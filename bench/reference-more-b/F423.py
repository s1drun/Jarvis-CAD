import cadquery as cq
bar = cq.Workplane("XY").box(100, 20, 4, centered=(False, True, False))
end = cq.Workplane("XY").circle(10).extrude(4)
lip = cq.Workplane("XY").box(3, 20, 4, centered=(False, True, False)).translate((97, 0, -4))
result = bar.union(end).union(lip)
