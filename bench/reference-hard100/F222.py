import cadquery as cq
bar = cq.Workplane("XY").box(200, 40, 15, centered=(True, True, False))
bar = bar.faces(">Z").workplane().pushPoints([(-70 + 20 * i, 5) for i in range(8)]).hole(12)
for x in (-90, 90):
    bar = bar.cut(cq.Workplane("XZ").center(x, 7.5).circle(2).extrude(25, both=True))
result = bar
