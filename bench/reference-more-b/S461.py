import cadquery as cq
result = cq.Workplane("XY").circle(20).extrude(40).cut(cq.Workplane("XY").polygon(6, 10 / 0.8660254).extrude(40))
