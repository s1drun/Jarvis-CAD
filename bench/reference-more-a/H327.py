import cadquery as cq
import math

helix = cq.Wire.makeHelix(15, 150, 6.75)
prof = cq.Workplane("XZ").center(6.75, 0).rect(1.5, 8)
result = prof.sweep(cq.Workplane("XY").add(helix), isFrenet=True)
