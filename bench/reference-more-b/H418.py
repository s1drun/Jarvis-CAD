import cadquery as cq
path = cq.Wire.makeHelix(5, 40, 6.75)
result = cq.Workplane("XZ").center(6.75, 0).circle(0.75).sweep(cq.Workplane("XY").add(path), isFrenet=True)
