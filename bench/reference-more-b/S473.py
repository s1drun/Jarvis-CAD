import cadquery as cq
coin = cq.Workplane("XY").circle(12.5).extrude(2)
rim = cq.Workplane("XY").workplane(offset=-0.5).circle(12.5).circle(11.5).extrude(3)
result = coin.union(rim)
