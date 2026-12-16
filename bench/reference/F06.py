import cadquery as cq, math
knob = cq.Workplane("XY").circle(15).extrude(15)
groove = cq.Workplane("XY").box(2, 2, 15, centered=(True, True, False))
for i in range(12):
    a = 360 / 12 * i
    knob = knob.cut(groove.translate((15, 0, 0)).rotate((0, 0, 0), (0, 0, 1), a))
result = knob.faces("<Z").workplane().hole(6, 12)
