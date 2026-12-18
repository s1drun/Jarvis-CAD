import cadquery as cq
skirt = cq.Workplane("XY").box(76, 76, 30, centered=(True, True, False)).cut(cq.Workplane("XY").box(70, 70, 30, centered=(True, True, False)))
roof = cq.Workplane("XY").workplane(offset=30).rect(76, 76).workplane(offset=15).rect(0.5, 0.5).loft()
result = skirt.union(roof)
