import cadquery as cq
rod = cq.Workplane("XY").circle(10).extrude(60)
for z in (10, 50):
    rod = rod.cut(cq.Workplane("YZ").center(0, z).circle(5).extrude(15, both=True))
result = rod
