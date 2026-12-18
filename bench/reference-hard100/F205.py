import cadquery as cq
top = cq.Workplane("XY").box(100, 60, 2, centered=(True, True, False)).translate((0, 0, 5))
lip = (cq.Workplane("XY").rect(95.6, 55.6).extrude(5)
       .cut(cq.Workplane("XY").rect(92.6, 52.6).extrude(5)))
result = top.union(lip)
