import cadquery as cq
flange = cq.Workplane("XY").circle(40).circle(4).extrude(4)
tube = cq.Workplane("XY").workplane(offset=4).circle(25).circle(22.5).extrude(80)
result = flange.union(tube)
