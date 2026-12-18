import cadquery as cq
arm = cq.Workplane("XY").center(100, 0).slot2D(250, 50).extrude(6)
r = arm.rotate((0, 0, 0), (0, 0, 1), 40).union(arm.rotate((0, 0, 0), (0, 0, 1), 140))
result = r.edges().fillet(2.5)
