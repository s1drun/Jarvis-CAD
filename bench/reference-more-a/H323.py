import cadquery as cq
import math

body = cq.Workplane("YZ").polyline([(0, 0), (200, 0), (200, 80), (0, 2.5)]).close().extrude(125, both=True)
cav = cq.Workplane("YZ").polyline([(-1, 2.5), (197.5, 2.5), (197.5, 90), (-1, 90)]).close().extrude(122.5, both=True)
pan = body.cut(cav)
handle = cq.Workplane("XY").box(25, 120, 15, centered=(True, False, False)).translate((0, 197.5, 65))
result = pan.union(handle)
