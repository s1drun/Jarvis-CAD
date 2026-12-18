import cadquery as cq
shaft = cq.Workplane("XY").circle(5).extrude(100)
path = cq.Wire.makeHelix(25, 75, 4.5)
blade_prof = cq.Workplane("XZ").center(12.25, 0).rect(15.5, 2)
blade = blade_prof.sweep(cq.Workplane("XY").add(path), isFrenet=True)
result = shaft.union(blade.translate((0, 0, 12.5)))
