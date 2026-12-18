import cadquery as cq
import math

result = (cq.Workplane("XY").circle(20).extrude(10)
          .union(cq.Workplane("XY").box(20, 20, 20, centered=(True, True, False)).translate((0, 0, 10)))
          .union(cq.Workplane("XY").sphere(10).translate((0, 0, 39.5))))
