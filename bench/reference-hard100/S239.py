import cadquery as cq
import math
pts = []
for q in range(-2, 3):
    for r in range(-2, 3):
        if abs(q + r) <= 2:
            pts.append((12 * (q + r / 2), 12 * r * math.sqrt(3) / 2))
result = cq.Workplane("XY").circle(35).extrude(3).faces(">Z").workplane().pushPoints(pts).hole(5)
