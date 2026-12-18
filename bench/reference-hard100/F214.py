import cadquery as cq
c = cq.Workplane("XZ").circle(9).circle(6).extrude(5, both=True)
c = c.cut(cq.Workplane("XY").box(9, 20, 10, centered=(True, True, False)).translate((0, 0, 3)))
stem = cq.Workplane("XZ").center(0, -18).rect(3, 22).extrude(5, both=True)
hook = (cq.Workplane("XZ").center(6, -28).circle(7.5).circle(4.5).extrude(5, both=True)
        .cut(cq.Workplane("XY").box(30, 20, 20, centered=(True, True, False)).translate((6, 0, -28))))
tip = cq.Workplane("XZ").center(12, -24).rect(3, 8).extrude(5, both=True)
result = c.union(stem).union(hook).union(tip)
