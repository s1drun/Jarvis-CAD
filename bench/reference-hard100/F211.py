import cadquery as cq
ring = cq.Workplane("XY").circle(16).circle(11).extrude(15)
ears = cq.Workplane("XY").box(14, 10, 15, centered=False).translate((13, -5, 0))
body = ring.union(ears)
slot = cq.Workplane("XY").box(20, 2, 15, centered=False).translate((9, -1, 0))
bolt = cq.Workplane("XZ").center(21, 7.5).circle(2).extrude(10, both=True)
result = body.cut(slot).cut(bolt).cut(cq.Workplane("XY").circle(11).extrude(15))
