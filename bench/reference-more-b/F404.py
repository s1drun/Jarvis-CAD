import cadquery as cq
tip = cq.Workplane("XY").rect(0.4, 0.4).workplane(offset=30).rect(15, 15).loft()
shaft = cq.Workplane("XY").workplane(offset=30).rect(15, 15).extrude(170)
cap = cq.Workplane("XY").workplane(offset=200).circle(25).extrude(10)
result = tip.union(shaft).union(cap)
