import cadquery as cq
import math

helix = cq.Wire.makeHelix(12, 60, 5.5)
coil = cq.Workplane("XZ").center(5.5, 0).circle(1.5).sweep(cq.Workplane("XY").add(helix), isFrenet=True)
bridge = cq.Workplane("YZ").center(0, 60).circle(2).extrude(5.5).union(cq.Workplane("XY").sphere(2.2).translate((5.5, 0, 60)))
shaft = cq.Workplane("XY").workplane(offset=58.5).circle(2).extrude(41.5 + 7.5)
handle = cq.Workplane("YZ").center(0, 107.5).circle(7.5).extrude(40, both=True)
result = coil.union(bridge).union(shaft).union(handle)
