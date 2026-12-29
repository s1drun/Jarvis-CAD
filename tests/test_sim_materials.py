from jarvis.sim.materials import MATERIALS, SW_NAMES, find, from_solidworks


def test_the_table_holds_the_nine_materials_in_order():
    assert list(MATERIALS) == ["pla", "petg", "abs", "asa", "pa12", "tpu", "al6061", "steel", "ss304"]
    assert all(m.source and m.strength_mpa > 0 and m.soft_kind for m in MATERIALS.values())


def test_printed_materials_use_tensile_strength_and_metals_yield():
    assert {m.strength_kind for m in MATERIALS.values() if m.printed} == {"tensile, printed"}
    assert {m.strength_kind for m in MATERIALS.values() if not m.printed} == {"yield"}
    assert MATERIALS["tpu"].elastomer and not MATERIALS["pla"].elastomer


def test_solidworks_names_map_and_unknown_ones_do_not():
    assert from_solidworks("6061 Alloy").key == "al6061" and from_solidworks("Plain Carbon Steel").key == "steel"
    assert from_solidworks("1060 Alloy") is None


def test_spoken_material_words_are_found():
    assert find("Nylon").key == "pa12" and find("aluminum").key == "al6061" and find("stainless").key == "ss304"
    assert find("wood") is None


def test_the_job_dict_carries_what_fc_job_needs():
    assert set(MATERIALS["pla"].job_dict()) == {"name", "e_mpa", "nu", "density_kg_m3", "alpha_per_k", "k_w_mk", "cp_j_kgk"}


def test_petg_stiffness_follows_the_prusament_tds_and_every_material_names_its_source():
    assert MATERIALS["petg"].e_mpa == 1500.0
    assert "tensile modulus" in MATERIALS["petg"].source
    assert all(m.source.strip() for m in MATERIALS.values())


def test_the_printed_rows_follow_their_data_sheets_or_the_lower_plausible_value():
    # checked 2026-12-18 against the sheets each source line names (final review minor 9); where a sheet prints a
    # lower value it is used, where no sheet could be checked the lower plausible printed value is, and it says so
    abs_, asa, pa12, tpu = (MATERIALS[k] for k in ("abs", "asa", "pa12", "tpu"))
    assert (abs_.e_mpa, abs_.strength_mpa) == (1800.0, 30.0)   # PolyLite ABS 2247 / 33.4, Bambu ABS 41: all higher
    assert (asa.e_mpa, asa.strength_mpa) == (1600.0, 30.0)     # Prusament ASA: 1.6 GPa, 42 MPa printed
    assert (tpu.e_mpa, tpu.strength_mpa) == (9.8, 26.0)        # Bambu TPU 95A HF: 9.8 MPa X-Y, 27.3 MPa X-Y
    assert (pa12.e_mpa, pa12.strength_mpa) == (1000.0, 30.0)   # unverified: the lower plausible printed value
    assert "unverified" in pa12.source.lower()
    assert "1.6 GPa" in asa.source and "9.8 MPa" in tpu.source and "2247" in abs_.source


def test_a_solidworks_nylon_says_in_its_source_line_that_printed_pa12_only_approximates_it():
    for sw_name in ("Nylon 101", "Nylon 6/10"):
        m = from_solidworks(sw_name)
        assert m.key == "pa12" and sw_name in m.source and "approximat" in m.source
        assert m.source.startswith(MATERIALS["pa12"].source)
    assert from_solidworks("PA12") == MATERIALS["pa12"]  # the same material: no note
