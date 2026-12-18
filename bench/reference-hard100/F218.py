import cadquery as cq
cap = cq.Workplane("XY").box(25, 25, 2, centered=(True, True, False)).translate((0, 0, 10))
plug = cq.Workplane("XY").rect(21.8, 21.8).extrude(10).cut(cq.Workplane("XY").rect(17.8, 17.8).extrude(8))
result = cap.union(plug)
