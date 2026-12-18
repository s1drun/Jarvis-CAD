import cadquery as cq
tube = cq.Workplane("XY").circle(30).circle(28).extrude(20)
rim = cq.Workplane("XY").workplane(offset=20).circle(32.5).circle(28).extrude(3)
result = tube.union(rim)
