import cadquery as cq
result = cq.Workplane("XY").sphere(10).cut(cq.Workplane("XY").circle(1).extrude(12, both=True))
