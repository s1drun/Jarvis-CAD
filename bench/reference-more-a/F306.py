import cadquery as cq
import math

plate = cq.Workplane("XY").box(12, 2.5, 15, centered=(True, False, False))
ledge = cq.Workplane("XY").box(12, 10, 2.5, centered=(True, False, False))
pin = cq.Workplane("XZ").center(0, 7.5).circle(2.5).extrude(8)
result = plate.union(ledge).union(pin)
