import cadquery as cq
plate = cq.Workplane("XY").box(30, 50, 4, centered=(True, True, False))
round_part = cq.Workplane("XY").center(0, -8).circle(5).extrude(4)
slot = cq.Workplane("XY").center(0, -2).slot2D(17, 5, angle=90).extrude(4)
result = plate.cut(round_part).cut(slot)
