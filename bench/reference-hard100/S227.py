import cadquery as cq
k = 1 / 0.8660254
result = cq.Workplane("XY").polygon(6, 25 * k).polygon(6, 21 * k).extrude(60)
