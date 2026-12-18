import cadquery as cq
import math
shaft = cq.Workplane("XY").circle(20).extrude(150).translate((0, 0, 10))
pts = [(20 * math.cos(2 * math.pi * i / 16), 20 * math.sin(2 * math.pi * i / 16)) for i in range(16)]
flutes = cq.Workplane("XY").workplane(offset=10).pushPoints(pts).circle(2).extrude(150)
shaft = shaft.cut(flutes)
blocks = (cq.Workplane("XY").box(50, 50, 10, centered=(True, True, False))
          .union(cq.Workplane("XY").box(50, 50, 10, centered=(True, True, False)).translate((0, 0, 160))))
result = blocks.union(shaft)
