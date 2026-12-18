import cadquery as cq
import math

wall = cq.Workplane("XY").box(6, 30, 150, centered=(False, True, False))
top = cq.Workplane("XY").box(150, 30, 6, centered=(False, True, False)).translate((0, 0, 144))
pts = [(6, 20), (40, 50), (90, 110), (140, 144)]
spine = cq.Workplane("XZ").spline(pts).val()
prof = cq.Workplane(cq.Plane(origin=(6, 0, 20), xDir=(0, 1, 0), normal=spine.tangentAt(0))).rect(30, 8)
brace = prof.sweep(cq.Workplane("XZ").spline(pts))
result = wall.union(top).union(brace)
