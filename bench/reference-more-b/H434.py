import cadquery as cq
tube = cq.Workplane("XY").circle(15).circle(13).extrude(60)
path = cq.Wire.makeHelix(8, 54, 15.75)
ridge = cq.Workplane("XZ").center(15.75, 0).rect(2.5, 2).sweep(cq.Workplane("XY").add(path), isFrenet=True)
result = tube.union(ridge.translate((0, 0, 3)))
