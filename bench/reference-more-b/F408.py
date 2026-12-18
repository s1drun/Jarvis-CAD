import cadquery as cq
import math
a = math.radians(15)
plate = cq.Workplane("XY").box(30, 4, 50, centered=(True, False, False))
pins = cq.Workplane("XY").pushPoints([(0, -4, 12.5), (0, -4, 37.5)]).cylinder(8, 2.75, direct=(0, 1, 0))
rod = cq.Workplane("XY").add(cq.Solid.makeCylinder(3, 72, cq.Vector(0, 2, 15), cq.Vector(0, math.cos(a), math.sin(a))))
result = plate.union(pins).union(rod)
