import cadquery as cq
import math

result = (cq.Workplane("XY").box(90, 90, 10, centered=(True, True, False))
          .union(cq.Workplane("XY").box(60, 60, 10, centered=(True, True, False)).translate((0, 0, 10)))
          .union(cq.Workplane("XY").box(30, 30, 10, centered=(True, True, False)).translate((0, 0, 20))))
