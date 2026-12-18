import cadquery as cq
import math

result = (cq.Workplane("XY").ellipse(15, 11).workplane(offset=150).ellipse(13, 9).workplane(offset=150).ellipse(16, 12)
          .loft(ruled=False))
