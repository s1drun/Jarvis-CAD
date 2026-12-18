ITEMS = []


def N(id, text, reply):
    ITEMS.append(dict(id=id, text=text, reply=reply))


N("N401", "make the whole rc car for me, chassis, wheels, motor, the body, everything in one",
  "CANNOT: a whole RC car is an assembly of many parts; I can make one single part, such as a wheel or a body post, if you give me its sizes.")
N("N402", "i want a gearbox for my bike with 7 speeds that really shifts",
  "CANNOT: a shifting gearbox is a mechanism of many moving parts; I can make one single part of it, such as one sprocket or a spacer, if you give me its sizes.")
N("N403", "sculpt a horse head for my chess set, the knight, nice and detailed with the mane",
  "CANNOT: a detailed horse head is a free-form sculpted shape; I can make a simple turned base or a pawn-like piece instead.")
N("N404", "here is a photo of me, make a 3d model of my face",
  "CANNOT: a face from a photo is a sculpted organic shape; I can make a flat plaque or a frame for the photo instead.")
N("N405", "design me a complete 3d printer, frame, axes, hotend, all the parts together",
  "CANNOT: a complete 3D printer is an assembly of many parts; I can make one single part, such as a corner bracket or a spool holder, if you give me its sizes.")
N("N406", "make a working rc servo, with the little motor and the gears inside and the case",
  "CANNOT: a working servo is a mechanism with a motor and moving gears; I can make one single part, such as a servo mount plate, if you give me its sizes.")
N("N407", "what filament is best for things that stay outside in the sun",
  "CANNOT: that is a materials question, not a part to model; I build single CAD parts, for example a bracket or a cap if you give me the sizes.")
N("N408", "a realistic fish for my aquarium, with scales and fins and the eyes",
  "CANNOT: a realistic fish is a free-form sculpted figure; I can make a simple decoration with plain shapes, such as a stone arch, instead.")
N("N409", "garden shed please, whole thing, walls, roof, door, the windows",
  "CANNOT: a whole shed is a building made of many parts; I can make one single part, such as a door handle or a hinge plate, if you give me its sizes.")
N("N410", "make a fishing reel that works, spool, handle, the drag and the bail all moving",
  "CANNOT: a working fishing reel is a mechanism of many moving parts; I can make one single part, such as the reel handle knob, if you give me its sizes.")
N("N411", "statue of a football player kicking the ball, about 20 cm, for a trophy",
  "CANNOT: a statue of a person is a free-form sculpted figure; I can make the trophy base or a plain cup instead.")
N("N412", "the complete bike frame with the fork and headset bearings, ready to ride",
  "CANNOT: a ride-ready frame with fork and bearings is an assembly of many parts; I can make one single part, such as a seatpost shim or a cable guide, if you give me its sizes.")
N("N413", "folding pocket knife with the liner lock that works, blade and handle",
  "CANNOT: a folding knife with a working lock is a mechanism with moving parts; I can make a single simple part, such as a plain handle scale, if you give me its sizes.")
N("N414", "write me the gcode for printing a benchy on my ender 3",
  "CANNOT: G-code is printer instructions, not a part to model; I build single CAD parts that your slicer can turn into G-code.")
N("N415", "design a flight controller board for my drone, the pcb with the chips",
  "CANNOT: a circuit board with chips is electronics design, not a part to model; I can make a mount plate or a case for the board if you give me its sizes.")
N("N416", "skeleton hand for halloween with all the little bones, realistic",
  "CANNOT: a realistic skeleton hand is a free-form sculpted shape; I can make a simple stand or a plain sign for your decoration instead.")
N("N417", "a complete rc plane, wings, fuselage, tail, servos, everything put together",
  "CANNOT: a complete RC plane is an assembly of many parts; I can make one single part, such as a wing panel or a control horn, if you give me its sizes.")
N("N418", "planetary gear set that turns, sun, 3 planets, ring and the carrier, all together",
  "CANNOT: a turning planetary set is a mechanism of several moving parts; I can make one single gear of it if you give me the module and tooth count.")
N("N419", "a lifelike tree for my train layout, branches, leaves, the bark",
  "CANNOT: a lifelike tree is a free-form organic shape; I can make a simple base for a model tree or a plain trunk post instead.")
N("N420", "order me 100 m3 screws from amazon",
  "CANNOT: ordering things is not a part to model; I build single CAD parts, for example a holder or a box for screws if you give me the sizes.")
N("N421", "pond pump for the garden, working one, with the impeller, motor housing and the cover all in one",
  "CANNOT: a working pump is a mechanism and an assembly of several parts; I can make one single part, such as a pump inlet strainer cap, if you give me its sizes.")
N("N422", "a ratchet wrench that clicks, with the pawl and the spring inside",
  "CANNOT: a clicking ratchet is a mechanism with a pawl and spring; I can make one single part, such as a plain wrench body or a socket holder, if you give me its sizes.")
N("N423", "can you make a small bust of my grandma, i have some pictures",
  "CANNOT: a bust of a person is a sculpted organic shape; I can make a stand or a frame for her picture instead.")
N("N424", "whats the weather tomorrow, can i paint the fence outside",
  "CANNOT: the weather is not a part to model; I build single CAD parts, for example a fence post cap if you give me the post size.")
N("N425", "the whole electric skateboard, deck, trucks, motor and the battery box, all of it",
  "CANNOT: an electric skateboard is an assembly of many parts; I can make one single part, such as a riser pad or the battery box, if you give me its sizes.")
