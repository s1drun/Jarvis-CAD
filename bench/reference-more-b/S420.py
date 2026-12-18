import cadquery as cq
result = cq.Workplane("XY").add(cq.Solid.makeTorus(16.5, 1.5))
