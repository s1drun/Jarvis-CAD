"""A fake SolidWorks for tests: records every adapter call (metres, like the real adapter) and models a plain block
so the selectors have real geometry to work on. No COM, no pywin32."""

from jarvis.cad.geometry import CadError, EdgeInfo, FaceInfo, pick_face, select_edges
from jarvis.cad.solidworks import NO_DOCUMENT, NoDocument


def block(lo, hi, holes=(), shanks=()):
    """Edges and faces of an axis-aligned box (metres), Y up; holes: (diameter, x, z) drilled down from the top;
    shanks: (diameter, x, z, y0, y1), round faces standing up along Y."""
    (x0, y0, z0), (x1, y1, z1) = lo, hi
    corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    edges = []
    for a in corners:
        for b in corners:
            if a < b and sum(a[i] != b[i] for i in range(3)) == 1:
                edges.append(EdgeInfo(handle=("edge", a, b), start=a, end=b))
    faces = [FaceInfo(handle=("face", n), planar=True, normal=n,
                      box_min=(x0 if n[0] <= 0 else x1, y0 if n[1] <= 0 else y1, z0 if n[2] <= 0 else z1),
                      box_max=(x1 if n[0] >= 0 else x0, y1 if n[1] >= 0 else y0, z1 if n[2] >= 0 else z0))
             for n in [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]]
    for d, x, z in holes:
        # one half-face each side, as SolidWorks splits a drilled hole
        for _ in range(2):
            faces.append(FaceInfo(handle="hole", planar=False, normal=None, box_min=(x - d / 2, y0, z - d / 2),
                                  box_max=(x + d / 2, y1, z + d / 2), cyl_origin=(x, y0, z), cyl_axis=(0, 1, 0),
                                  cyl_radius=d / 2, cyl_inward=True, cyl_span_deg=180.0))
        edges.append(EdgeInfo(handle="seam", start=(x + d / 2, y0, z), end=(x + d / 2, y1, z), seam=True))
    for d, x, z, s0, s1 in shanks:
        faces.append(FaceInfo(handle="shank", planar=False, normal=None, box_min=(x - d / 2, s0, z - d / 2),
                              box_max=(x + d / 2, s1, z + d / 2), cyl_origin=(x, s0, z), cyl_axis=(0, 1, 0),
                              cyl_radius=d / 2, cyl_inward=False, cyl_span_deg=360.0))
    return edges, faces


class FakePart:
    def __init__(self, title="Bracket", kind="part", path="", box=None, holes=(), features=(), material=None,
                 mass=None, fail=None, dims=(), shanks=()):
        self.title, self.kind, self.path = title, kind, path
        self.calls = []
        self._features = list(features)
        self._box = box
        self._holes = holes
        self._shanks = shanks
        self._material = material
        self._mass = mass
        self.fail = fail or {}  # method name -> CadError text
        self._undone = []  # what undo_once took, for redo_once
        self._dims = list(dims)  # (name, metres or radians, is_angle)

    # What each step adds to the feature tree, as SolidWorks names it.
    _MADE = {"sketch": ("Sketch", "ProfileFeature"), "extrude": ("Boss-Extrude", "Extrusion"),
             "cut": ("Cut-Extrude", "ICE"), "fillet": ("Fillet", "Fillet"), "chamfer": ("Chamfer", "Chamfer"),
             "shell": ("Shell", "Shell"), "revolve": ("Revolve", "Revolution"), "plane": ("Plane", "RefPlane"),
             "pattern_circular": ("CirPattern", "CirPattern"), "pattern_linear": ("LPattern", "LPattern"),
             "mirror": ("Mirror", "MirrorPattern"), "axis": ("Axis", "RefAxis"), "axis_of": ("Axis", "RefAxis"),
             "plane_at_angle": ("Plane", "RefPlane"), "plane_through": ("Plane", "RefPlane"),
             "helix": ("Helix/Spiral", "Helix"), "sweep": ("Sweep", "Sweep"), "sweep_cut": ("Cut-Sweep", "SweepCut"),
             "loft": ("Loft", "Blend"), "loft_cut": ("Cut-Loft", "BlendCut"),
             "thread": ("Thread", "Thread"), "hole_wizard": ("CBORE for M4 Hex Socket Head Cap Screw", "HoleWzd"),
             "rib": ("Rib", "Rib"), "draft": ("Draft", "Draft"), "dome": ("Dome", "Dome"),
             "text": ("Cut-Extrude", "ICE"), "cosmetic_thread": ("Cosmetic Thread", "CosmeticThread")}

    def _do(self, name, *args):
        self.calls.append((name, *args))
        if name in self.fail:
            raise CadError(self.fail[name])
        if name in self._MADE:
            base, kind = self._MADE[name]
            n = 1 + sum(1 for f, _ in self._features if f.startswith(base))
            self._features.append((f"{base}{n}", kind))

    def feature_names(self):
        return [n for n, _ in self._features]

    def delete_features(self, names):
        self.calls.append(("delete", list(names)))
        if "delete" in self.fail:
            raise CadError(self.fail["delete"])
        self._features = [f for f in self._features if f[0] not in names]

    # cad_api: the raw roots a test gives (fake COM objects), and what the tool needs around them
    roots = None
    errors = ()

    def api_roots(self):
        return self.roots

    def leave_sketch(self):
        self.calls.append(("leave_sketch",))

    def pick(self, what, append, mark, near):
        self.calls.append(("pick", what, append, mark, near))

    def view(self):
        self.calls.append(("view",))
        return "QUJD"

    def feature_errors(self, names):
        self.calls.append(("feature_errors", list(names)))
        return [e for e in self.errors if e[0] in names]

    def undo_once(self):
        self.calls.append(("undo_once",))
        if "undo" in self.fail:
            raise RuntimeError(self.fail["undo"])
        if self._features:
            self._undone.append(self._features.pop())

    def redo_once(self):
        self.calls.append(("redo_once",))
        if self._undone:
            self._features.append(self._undone.pop())

    def units(self):
        return "mm"

    def features(self):
        return list(self._features)

    def has_open_sketch(self):
        return bool(self._features) and self._features[-1][1] == "ProfileFeature"

    def bounding_box(self):
        return self._box

    def mass_properties(self):
        return self._mass

    def material(self):
        return self._material

    def faces(self):
        return block(*self._box, holes=self._holes, shanks=self._shanks)[1] if self._box else []

    def round_faces(self):
        return [f for f in self.faces() if f.cyl_axis is not None]

    def edges(self):
        return block(*self._box, holes=self._holes)[0] if self._box else []

    def edges_for(self, which):
        if self._box is None:
            raise CadError("There is no solid to work on yet, sir. Extrude a sketch first.")
        return select_edges(self.edges(), self._box, which)

    def sketch(self, on, prims, near=None):
        """Recorded as ("sketch", on, pieces, near): pieces in mm, rounded, e.g. ("circle", (35.0, 15.0), 4.2)."""
        pieces = []
        for p in prims:
            mm = lambda q: (round(q[0] * 1000, 3), round(q[1] * 1000, 3))  # noqa: E731
            kind = type(p).__name__.lower()
            if kind == "circle":
                pieces.append(("circle", mm(p.c), round(p.r * 1000, 3)))
            elif kind == "arc":
                pieces.append(("arc", mm(p.a), mm(p.b), mm(p.mid)))
            elif kind == "spline":
                pieces.append(("spline", *[mm(q) for q in p.points]))
            elif kind == "ellipse":
                pieces.append(("ellipse", mm(p.c), mm(p.major), mm(p.minor)))
            elif kind == "point":
                pieces.append(("point", mm(p.p)))
            else:
                pieces.append((kind, mm(p.a), mm(p.b)))
        self._do("sketch", on, pieces, near)
        return self._features[-1][0]

    def extrude(self, depth, both=False, reverse=False):
        self._do("extrude", depth, both) if not reverse else self._do("extrude", depth, both, "reverse")

    def cut(self, depth, reverse=False):
        self._do("cut", depth) if not reverse else self._do("cut", depth, "reverse")

    def revolve(self, angle, cut=False):
        self._do("revolve", round(angle, 6), cut)

    def plane(self, base, offset, near=None):
        self._do("plane", base, offset)
        return self._features[-1][0]

    def axis(self, a, b):
        self._do("axis", a, b)
        return self._features[-1][0]

    def axis_of(self, near):
        self._do("axis_of", near)
        return self._features[-1][0]

    def plane_at_angle(self, base, about, angle, near=None):
        self._do("plane_at_angle", base, about, angle)
        return self._features[-1][0]

    def plane_through(self, points):
        self._do("plane_through", points)
        return self._features[-1][0]

    def helix(self, sketch, pitch, revolutions, start, clockwise, taper=0.0):
        self._do("helix", sketch, pitch, revolutions, start, clockwise)
        return self._features[-1][0]

    def sweep(self, profile, path, cut):
        self._do("sweep_cut" if cut else "sweep", profile, path)

    def loft(self, profiles, cut):
        self._do("loft_cut" if cut else "loft", list(profiles))

    def thread(self, face, near, t, length, inside):
        self._do("thread", face, near, t, length, inside)
        return self._features[-1][0]

    def rib(self, sketch, thickness, both, flip):
        self._do("rib", sketch, thickness, both, flip)

    sides = 4  # how many faces a draft of the 'sides' finds

    def draft(self, faces, neutral, angle, near):
        self._do("draft", list(faces), neutral, angle, near)
        return self.sides if list(faces) == ["sides"] else len(faces)

    def dome(self, face, height, near):
        self._do("dome", face, height, near)

    def text(self, on, text, height, center, angle, depth, emboss, near):
        self._do("text", on, text, height, center, angle, depth, emboss, near)

    def hole_wizard(self, on, near, positions, kind, size, depth):
        self._do("hole_wizard", on, near, list(positions), kind, size, depth)
        return self._features[-1][0]

    def cosmetic_thread(self, face, near, t, length, inside):
        self._do("cosmetic_thread", face, near, t, length, inside)
        return self._features[-1][0]

    def planes(self):
        return [n for n, t in self._features if t == "RefPlane"]

    def dimensions(self):
        return list(self._dims)

    def set_dimension(self, name, value):
        self._do("set_dimension", name, round(value, 9))
        self._dims = [(n, value if n == name else v, ang) for n, v, ang in self._dims]

    def set_material(self, name):
        self._do("set_material", name)
        self._material = name

    def save_as(self, path):
        self._do("save_as", path)
        self.path = path

    def fillet(self, radius, edges):
        self._do("fillet", radius, len(edges))

    def chamfer(self, distance, edges):
        self._do("chamfer", distance, len(edges))

    def shell(self, thickness, open_face, near=None):
        self._do("shell", thickness, open_face)

    def pattern_circular(self, features, count, angle):
        self._do("pattern_circular", list(features), count, round(angle, 6))

    def pattern_linear(self, features, count, step):
        self._do("pattern_linear", list(features), count, tuple(round(c, 9) for c in step))

    def mirror(self, features, plane):
        self._do("mirror", list(features), plane)

    def export(self, path):
        self._do("export", path)

    def save(self):
        self._do("save")


class FakeApp:
    def __init__(self, part=None, new=None):
        self.part, self.new, self.calls = part, new or FakePart(title="Part1"), []
        self.made = []  # every part new_part gave, in order
        self.docs = {}  # open documents by title, for `document` (the simulation looks parts up by file name)
        self.dirty = set()  # titles with unsaved changes

    def document(self, title):
        """The open document with this title (case-insensitive), or None."""
        for name, part in self.docs.items():
            if name.lower() == str(title).lower():
                return part
        return None

    def unsaved_titles(self):
        return sorted(self.dirty)

    def active_doc(self):
        if self.part is None:
            raise NoDocument(NO_DOCUMENT)
        return self.part

    def new_part(self):
        self.calls.append("new_part")
        self.part = self.new if not self.made else FakePart(title=f"Part{len(self.made) + 1}")
        self.made.append(self.part)
        return self.part

    def close(self, title):
        self.calls.append(("close", title))
        if self.part is not None and self.part.title == title:
            self.part = None

    def closed(self):
        return [k[1] for k in self.calls if isinstance(k, tuple) and k[0] == "close"]


class FakeAssembly(FakePart):
    """Records the assembly calls (metres, like the adapter). insert names components '<file stem>-<n>'."""

    def __init__(self, title="Assem1", clashes=()):
        super().__init__(title=title, kind="assembly")
        self.clashes = list(clashes)
        self._count = {}

    def insert(self, path, at):
        stem = path.replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
        self._count[stem] = self._count.get(stem, 0) + 1
        self._do("insert", stem, tuple(round(v, 9) for v in at))
        return f"{stem}-{self._count[stem]}"

    def fix(self, comp, at, flip):
        self._do("fix", comp, tuple(round(v, 9) for v in at), flip)

    def turn_on_axis(self, comp, at, flip):
        self._do("turn_on_axis", comp, tuple(round(v, 9) for v in at), flip)

    def turn_together(self, a, b):
        self._do("turn_together", a, b)

    def remove(self, comp):
        self._do("remove", comp)

    def gear_mate(self, a, b, za, zb):
        self._do("gear_mate", a, b, za, zb)

    def interferences(self):
        self._do("interferences")
        return list(self.clashes)


def _assembly_app_methods():
    def new_assembly(self):
        self.calls.append("new_assembly")
        self.asm = getattr(self, "asm", None) or FakeAssembly()
        self.part = self.asm
        return self.asm

    def assembly(self, title):
        self.calls.append(("assembly", title))
        if getattr(self, "asm", None) is None or self.asm.title != title:
            raise CadError(f"SolidWorks hasn't got {title} open any more, sir.")
        self.part = self.asm
        return self.asm

    def open_part(self, path):
        self.calls.append(("open_part", path))
        for p in self.made:
            if p.path == path:
                self.part = p
                return p
        raise CadError(f"SolidWorks wouldn't open {path}, sir.")
    return new_assembly, assembly, open_part


FakeApp.new_assembly, FakeApp.assembly, FakeApp.open_part = _assembly_app_methods()
