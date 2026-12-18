import cadquery as cq
block = cq.Workplane("XY").box(50, 30, 20)
for plane in ("XY", "YZ", "XZ"):
    block = block.cut(cq.Workplane(plane).circle(5).extrude(40, both=True))
result = block
