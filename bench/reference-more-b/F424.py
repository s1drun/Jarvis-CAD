import cadquery as cq
base = cq.Workplane("XY").polygon(6, 40 / 0.8660254).extrude(6)
ring = cq.Workplane("XY").workplane(offset=6).circle(15).circle(10).extrude(6)
result = base.union(ring)
