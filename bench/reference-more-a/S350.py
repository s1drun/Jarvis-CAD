import cadquery as cq
import math

c = cq.Workplane("XY").box(50, 50, 50, centered=False)
pts = [cq.Vector(50, 50, 50), cq.Vector(30, 50, 50), cq.Vector(50, 30, 50), cq.Vector(50, 50, 30)]
faces = [cq.Face.makeFromWires(cq.Wire.makePolygon([pts[a], pts[b], pts[c]], close=True)) for a, b, c in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))]
tet = cq.Solid.makeSolid(cq.Shell.makeShell(faces))
result = c.cut(cq.Workplane("XY").add(tet))
