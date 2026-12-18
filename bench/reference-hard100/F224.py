import cadquery as cq
w = cq.Workplane("XZ")
top = w.center(23, 1.5).rect(46, 3).extrude(-20)
back = cq.Workplane("XZ").center(1.5, -23.5).rect(3, 53).extrude(-20)
front = cq.Workplane("XZ").center(44.5, -58.5).rect(3, 123).extrude(-20)
hook = (cq.Workplane("XZ").center(56.5, -120).circle(13.5).circle(10.5).extrude(-20)
        .cut(cq.Workplane("XY").box(40, 40, 30, centered=(True, False, False)).translate((56.5, 0, -120))))
tip = cq.Workplane("XZ").center(68.5, -115).rect(3, 10).extrude(-20)
result = top.union(back).union(front).union(hook).union(tip)
