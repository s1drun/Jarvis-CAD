import cadquery as cq
import math

main = cq.Workplane("XY").circle(25).extrude(150)
br = cq.Workplane("XY").circle(25).extrude(100).rotate((0, 0, 0), (0, 1, 0), 45).translate((0, 0, 50))
bore = cq.Workplane("XY").circle(22).extrude(150)
bbore = cq.Workplane("XY").circle(22).extrude(101).rotate((0, 0, 0), (0, 1, 0), 45).translate((0, 0, 50))
result = main.union(br).cut(bore).cut(bbore)
