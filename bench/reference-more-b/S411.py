import cadquery as cq
top = cq.Workplane("XY").center(0, 22).rect(30, 4).extrude(100)
stem = cq.Workplane("XY").center(0, 10).rect(4, 20).extrude(100)
result = top.union(stem)
