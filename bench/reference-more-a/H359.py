import cadquery as cq
import math

head = cq.Workplane("XY").box(15, 5, 30, centered=(True, True, False)).edges("|Z").fillet(2)
body = (cq.Workplane("XY").workplane(offset=29).ellipse(6, 4).workplane(offset=11).ellipse(3.5, 2.5)
        .workplane(offset=80).ellipse(9, 6.5).workplane(offset=60).ellipse(7, 5).loft(ruled=False))
result = head.union(body)
