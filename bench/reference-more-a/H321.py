import cadquery as cq
import math

feet = cq.Workplane("XY").pushPoints([(-48, 0), (48, 0)]).circle(7).extrude(6)
path = cq.Workplane("XZ").moveTo(-48, 4).spline([(-35, 24), (0, 30), (35, 24), (48, 4)], includeCurrent=True,
                                                  tangents=[(0, 1), (0, -1)])
prof = cq.Workplane(cq.Plane(origin=(-48, 0, 4), xDir=(1, 0, 0), normal=(0, 0, 1))).ellipse(4.5, 7)
grip = prof.sweep(path)
r = feet.union(grip)
result = r.cut(cq.Workplane("XY").pushPoints([(-48, 0), (48, 0)]).circle(1.65).extrude(10))
