import cadquery as cq
tyre = cq.Workplane("XY").circle(40).circle(25).extrude(35).edges(cq.selectors.RadiusNthSelector(1)).fillet(8)
groove = cq.Workplane("XY").box(4, 3, 40, centered=(False, True, False)).translate((38, 0, -2))
for i in range(20):
    tyre = tyre.cut(groove.rotate((0, 0, 0), (0, 0, 1), i * 18))
result = tyre
