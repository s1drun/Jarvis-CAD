import cadquery as cq
result = cq.Workplane("XY").box(100, 60, 8).edges("|Z").chamfer(3).faces(">Z").workplane().rect(40, 20).cutThruAll()
