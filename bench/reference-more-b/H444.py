import cadquery as cq
path = cq.Wire.makeHelix(100, 600, 30)
result = cq.Workplane("XZ").center(30, 0).circle(4).sweep(cq.Workplane("XY").add(path), isFrenet=True)
