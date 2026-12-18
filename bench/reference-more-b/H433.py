import cadquery as cq
dome = cq.Workplane("XY").sphere(50).cut(cq.Workplane("XY").sphere(48))
dome = dome.intersect(cq.Workplane("XY").box(110, 110, 60, centered=(True, True, False)))
flange = cq.Workplane("XY").circle(60).circle(48).extrude(3)
result = dome.union(flange)
