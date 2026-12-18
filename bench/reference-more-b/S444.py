import cadquery as cq
result = cq.Workplane("XY").sphere(20).cut(cq.Workplane("XY").workplane(offset=-20).circle(4).extrude(20))
