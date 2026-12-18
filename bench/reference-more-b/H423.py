import cadquery as cq
R = (225 ** 2 + 20 ** 2) / 40
shell = cq.Workplane("XZ").center(0, R).circle(R + 4).circle(R).extrude(100, both=True)
plan = cq.Workplane("XY").ellipse(225, 90).extrude(60, both=True)
result = shell.intersect(plan)
