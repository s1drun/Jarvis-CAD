import cadquery as cq
import math

outer = cq.Workplane("XY").rect(50, 50).workplane(offset=150).rect(200, 200).loft()
k = 2 / math.cos(math.atan(75 / 150))
inner = cq.Workplane("XY").workplane(offset=-1).rect(50 - 2 * k - 0.5 * 2 * 75 / 150, 50 - 2 * k - 0.5 * 2 * 75 / 150).workplane(offset=152).rect(200 - 2 * k + 0.5 * 2 * 75 / 150, 200 - 2 * k + 0.5 * 2 * 75 / 150).loft()
result = outer.cut(inner)
