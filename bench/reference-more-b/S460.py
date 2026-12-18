import cadquery as cq
result = cq.Workplane("XY").box(80, 40, 20).edges("|X and >Z and >Y").chamfer(10)
