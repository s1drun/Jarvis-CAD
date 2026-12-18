import cadquery as cq
cup = cq.Workplane("XY").circle(40).extrude(95).faces(">Z").workplane().hole(74, 90)
path = cq.Workplane("XZ").moveTo(37, 22).lineTo(45, 22).tangentArcPoint((45, 74), relative=False).lineTo(37, 74)
handle = cq.Workplane("YZ").workplane(offset=37).center(0, 22).ellipse(6, 4).sweep(path)
result = cup.union(handle).cut(cq.Workplane("XY").circle(37).extrude(90).translate((0, 0, 5)))
