import cadquery as cq
import math

c = cq.Workplane("XY").circle(20).extrude(100)
tn = math.tan(math.radians(30))
cutter = cq.Workplane("XZ").polyline([(-25, 60 + 5 * tn), (25, 60 - 45 * tn), (25, 150), (-25, 150)]).close().extrude(30, both=True)
result = c.cut(cutter)
