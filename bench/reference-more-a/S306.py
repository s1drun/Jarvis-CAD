import cadquery as cq
import math

result = cq.Workplane("XY").polyline([(0, 0), (20, 0), (20, 2.5), (2.5, 2.5), (2.5, 50), (-17.5, 50), (-17.5, 47.5),
                                      (0, 47.5)]).close().extrude(80)
