import cadquery as cq
import math
r = cq.Workplane("XY").box(40, 40, 40)
for sx in (-1, 1):
    for sy in (-1, 1):
        for sz in (-1, 1):
            n = cq.Vector(sx, sy, sz).normalized()
            cut = cq.Workplane("XY").box(100, 100, 100).translate((0, 0, 50 + 50 / math.sqrt(3)))
            axis = cq.Vector(0, 0, 1).cross(n)
            r = r.cut(cut.rotate((0, 0, 0), axis.toTuple(), math.degrees(math.acos(n.z))))
result = r
