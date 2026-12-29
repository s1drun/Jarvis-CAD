"""Material properties and lookups for the simulation."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Material:
    key: str
    name: str            # said aloud
    e_mpa: float
    nu: float
    density_kg_m3: float
    strength_mpa: float
    strength_kind: str   # "tensile, printed" or "yield"
    alpha_per_k: float
    k_w_mk: float
    cp_j_kgk: float
    soft_c: float
    soft_kind: str
    printed: bool
    elastomer: bool
    source: str

    def job_dict(self) -> dict:
        return {
            "name": self.name,
            "e_mpa": self.e_mpa,
            "nu": self.nu,
            "density_kg_m3": self.density_kg_m3,
            "alpha_per_k": self.alpha_per_k,
            "k_w_mk": self.k_w_mk,
            "cp_j_kgk": self.cp_j_kgk,
        }


MATERIALS: dict[str, Material] = {
    "pla": Material(
        "pla", "printed PLA", 2300.0, 0.36, 1240.0, 35.0, "tensile, printed",
        68e-6, 0.13, 1800.0, 55.0, "glass transition", True, False,
        "Prusament PLA and Bambu PLA Basic TDS, printed specimens, lower value",
    ),
    "petg": Material(
        "petg", "printed PETG", 1500.0, 0.38, 1270.0, 30.0, "tensile, printed",
        60e-6, 0.20, 1200.0, 70.0, "HDT 0.45 MPa", True, False,
        "Prusament PETG TDS (tensile modulus ~1.5 GPa)",
    ),
    "abs": Material(
        "abs", "printed ABS", 1800.0, 0.35, 1040.0, 30.0, "tensile, printed",
        90e-6, 0.17, 1400.0, 85.0, "HDT 0.45 MPa", True, False,
        "Polymaker PolyLite ABS TDS V5.6 (E X-Y 2247 / Z 2081 MPa, tensile X-Y 33.4 / Z 29.7 MPa) and Bambu ABS "
        "TDS (tensile X-Y 41 / Z 32 MPa); the 1.8 GPa and 30 MPa used are below both",
    ),
    "asa": Material(
        "asa", "printed ASA", 1600.0, 0.35, 1070.0, 30.0, "tensile, printed",
        90e-6, 0.17, 1400.0, 90.0, "HDT 0.45 MPa", True, False,
        "Prusament ASA TDS v1.1 (2024-05-20), printed horizontal: tensile modulus 1.6 GPa, tensile strength "
        "42 MPa; the 30 MPa used is below it",
    ),
    "pa12": Material(
        "pa12", "printed nylon (PA12)", 1000.0, 0.40, 1010.0, 30.0, "tensile, printed",
        110e-6, 0.23, 1700.0, 60.0, "HDT 1.8 MPa, dry", True, False,
        "Unverified: Polymaker and Bambu publish no plain PA12 sheet (PA12-CF only); the lower plausible printed "
        "unfilled PA12 values are used (E 1.0 GPa, tensile 30 MPa)",
    ),
    "tpu": Material(
        "tpu", "printed TPU 95A", 9.8, 0.48, 1210.0, 26.0, "tensile, printed",
        150e-6, 0.20, 1800.0, 60.0, "softens", True, True,
        "Bambu TPU 95A HF TDS V1.0: Young's modulus X-Y 9.8 MPa (Z 7.4), tensile X-Y 27.3 MPa (Z 22.3)",
    ),
    "al6061": Material(
        "al6061", "6061-T6 aluminium", 68900.0, 0.33, 2700.0, 276.0, "yield",
        23.6e-6, 167.0, 896.0, 150.0, "T6 temper starts to weaken", False, False,
        "MatWeb 6061-T6",
    ),
    "steel": Material(
        "steel", "AISI 1020 steel (hot rolled)", 200000.0, 0.29, 7870.0, 210.0, "yield",
        11.7e-6, 51.9, 486.0, 400.0, "strength falls", False, False,
        "MatWeb AISI 1020 hot rolled",
    ),
    "ss304": Material(
        "ss304", "304 stainless", 193000.0, 0.29, 8000.0, 215.0, "yield",
        17.3e-6, 16.2, 500.0, 425.0, "strength falls", False, False,
        "MatWeb AISI 304 annealed",
    ),
}


SW_NAMES: dict[str, str] = {
    "PLA": "pla",
    "PETG": "petg",
    "ABS": "abs",
    "ASA": "asa",
    "Nylon 6/10": "pa12",
    "Nylon 101": "pa12",
    "PA12": "pa12",
    "TPU": "tpu",
    "6061 Alloy": "al6061",
    "6061-T6 (SS)": "al6061",
    "AISI 304": "ss304",
    "Plain Carbon Steel": "steel",
    "AISI 1020": "steel",
}


def find(words: str) -> Material | None:
    text = words.lower().strip()
    if not text:
        return None
    # Exact key match first.
    if text in MATERIALS:
        return MATERIALS[text]
    # Exact name match (lowercased) next.
    for material in MATERIALS.values():
        if material.name.lower() == text:
            return material
    # Alias containment, first hit wins; "stainless" before "steel".
    aliases = (
        ("nylon", "pa12"),
        ("aluminium", "al6061"),
        ("aluminum", "al6061"),
        ("stainless", "ss304"),
        ("steel", "steel"),
    )
    for alias, key in aliases:
        if alias in text:
            return MATERIALS[key]
    return None


# SolidWorks materials that only one of mine stands in for: the report's source line says so.
SW_APPROXIMATE: dict[str, str] = {
    "Nylon 6/10": "a moulded nylon, not printed",
    "Nylon 101": "a moulded nylon 6/6, stiffer and stronger than printed PA12",
}


def from_solidworks(name: str) -> Material | None:
    target = name.strip().lower()
    for sw_name, key in SW_NAMES.items():
        if sw_name.lower() == target:
            material = MATERIALS.get(key)
            if material is not None and sw_name in SW_APPROXIMATE:
                material = replace(material, source=f"{material.source}; SolidWorks' {sw_name} "
                                   f"({SW_APPROXIMATE[sw_name]}) is approximated by these values")
            return material
    return None


KNOCK_DOWN = "Printed parts are often about half as strong across the layers as along them (Prusament TDS: Z-direction tensile strength roughly half the XY value)."
FILM_STILL_W_M2K = 6.0
FILM_FAN_W_M2K = 25.0
FILM_SOURCE = "still air 6 W/m²K and a fan 25 W/m²K: typical convection coefficients for air (Incropera, Fundamentals of Heat and Mass Transfer, table 1.1: free convection of gases 2-25, forced 25-250)"
ASK_MATERIAL = "What is the {part} made of, sir? I know PLA, PETG, ABS, ASA, nylon, TPU, 6061 aluminium, steel and 304 stainless."
ASK_SW_MATERIAL = "SolidWorks says the {part} is {name}; which of mine is closest, sir: PLA, PETG, ABS, ASA, nylon, TPU, 6061 aluminium, steel or 304 stainless?"
