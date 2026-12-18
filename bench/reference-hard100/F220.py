import cadquery as cq
plate = cq.Workplane("YZ").center(0, 5).rect(40, 60).extrude(5)
plate = plate.cut(cq.Workplane("YZ").pushPoints([(0, -15), (0, 25)]).circle(2.5).extrude(5))
arm = cq.Workplane("XY").box(102, 10, 10, centered=False).translate((4, -5, 0))
ring = cq.Workplane("XY").center(148, 0).circle(45).circle(40).extrude(10)
result = plate.union(arm).union(ring)
