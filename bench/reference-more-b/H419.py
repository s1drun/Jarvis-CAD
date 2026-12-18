import cadquery as cq
path = cq.Wire.makeHelix(12, 100, 10.5)
result = cq.Workplane("XZ").center(10.5, 0).rect(1, 6).sweep(cq.Workplane("XY").add(path), isFrenet=True)
