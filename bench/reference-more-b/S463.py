import cadquery as cq
a = cq.Workplane("XY").cylinder(60, 10, direct=(1, 0, 0))
b = cq.Workplane("XY").circle(10).extrude(40)
result = a.union(b)
