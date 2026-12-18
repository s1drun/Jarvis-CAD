import cadquery as cq
result = cq.Workplane("XY").box(300, 200, 18).edges("|Z").chamfer(30)
