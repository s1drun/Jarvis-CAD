import cadquery as cq
top = cq.Workplane("XY").box(30, 33, 3, centered=(True, False, False)).translate((0, 0, 28))
bot = cq.Workplane("XY").box(30, 33, 3, centered=(True, False, False))
web = cq.Workplane("XY").box(30, 3, 31, centered=(True, False, False))
loop = cq.Workplane("YZ").center(-5.5, 15.5).circle(7.5).circle(5).extrude(15, both=True)
result = top.union(bot).union(web).union(loop)
