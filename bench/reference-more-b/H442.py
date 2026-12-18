import cadquery as cq
R = (150 ** 2 + 50 ** 2) / 100
bowl = cq.Workplane("XY").sphere(R).translate((0, 0, R)).intersect(cq.Workplane("XY").rect(320, 320).extrude(50))
bowl = bowl.cut(cq.Workplane("XY").sphere(R - 4).translate((0, 0, R)))
post = cq.Workplane("XY").workplane(offset=-200).circle(30).circle(26).extrude(203)
result = bowl.union(post)
