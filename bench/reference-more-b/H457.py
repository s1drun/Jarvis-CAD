import cadquery as cq
import math
ang = -math.degrees(math.atan(10 / 25))
path = cq.Wire.makeHelix(5, 25, 14.25, angle=ang)
result = cq.Workplane("XZ").center(14.25, 0).circle(0.75).sweep(cq.Workplane("XY").add(path), isFrenet=True)
