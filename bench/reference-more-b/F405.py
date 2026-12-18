import cadquery as cq
plate = cq.Workplane("XY").box(95, 66, 3, centered=(True, True, False))
posts = cq.Workplane("XY").workplane(offset=3).rect(58, 49, forConstruction=True).vertices().circle(3).extrude(5)
holes = cq.Workplane("XY").rect(58, 49, forConstruction=True).vertices().circle(1.25).extrude(8)
result = plate.union(posts).cut(holes)
