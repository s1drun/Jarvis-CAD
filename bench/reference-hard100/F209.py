import cadquery as cq
body = cq.Workplane("XY").box(80, 20, 20, centered=(True, True, False))
for x in (-30, -15, 0, 15, 30):
    chan = cq.Workplane("XZ").center(x, 13).circle(3).extrude(15, both=True)
    gap = cq.Workplane("XY").box(4, 30, 8, centered=(True, True, False)).translate((x, 0, 13))
    body = body.cut(chan).cut(gap)
result = body
