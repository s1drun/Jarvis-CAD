import cadquery as cq
a = cq.Workplane("YZ").circle(10).extrude(40, both=True)
b = cq.Workplane("XZ").circle(10).extrude(40, both=True)
result = a.union(b)
