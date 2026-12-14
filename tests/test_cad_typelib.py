"""The SolidWorks type library reader: its cache, and how COM type descriptions become VT codes."""
import json
import os

from jarvis.cad import typelib
from jarvis.cad.typelib import Member, TypeInfo


def _data(rib_params=("Is2Sided", "Thickness")):
    return {"interfaces": {"IFeatureManager": {"InsertRib": ["method", list(rib_params), [11, 5], [False, False], 0,
                                                             ""]}},
            "constants": {"swEndCondBlind": 0}, "iids": {"IFeatureManager": "{0000}"}}


def test_typelib_cache_rebuilds_when_the_tlb_changes(tmp_path):
    tlb = tmp_path / "sldworks.tlb"
    tlb.write_bytes(b"x" * 10)
    cache = tmp_path / "solidworks_api.json"
    reads = []

    def read(paths):
        reads.append(list(paths))
        return _data(("Is2Sided", "Thickness") if len(reads) == 1 else ("Is2Sided", "Thickness", "Extra"))

    first = typelib.load([tlb], cache, read=read)
    assert first.members("IFeatureManager")["InsertRib"] == Member("InsertRib", "method", ("Is2Sided", "Thickness"),
                                                                    (11, 5), (False, False), 0, "")
    again = typelib.load([tlb], cache, read=read)
    assert len(reads) == 1 and again.members("IFeatureManager") == first.members("IFeatureManager")  # from the cache
    tlb.write_bytes(b"x" * 11)  # SolidWorks was updated
    os.utime(tlb, (1, 1))
    changed = typelib.load([tlb], cache, read=read)
    assert len(reads) == 2
    assert changed.members("IFeatureManager")["InsertRib"].params == ("Is2Sided", "Thickness", "Extra")
    assert json.loads(cache.read_text(encoding="utf-8"))["interfaces"]["IFeatureManager"]["InsertRib"][1][-1] == "Extra"


def test_a_missing_type_library_says_so(tmp_path):
    import pytest
    from jarvis.cad.geometry import CadError
    with pytest.raises(CadError, match="type library"):
        typelib.load([tmp_path / "nope.tlb"], tmp_path / "c.json", read=lambda p: _data())


def test_type_info_lookups():
    t = TypeInfo(_data())
    assert t.interfaces() == ["IFeatureManager"]
    assert t.constants() == {"swEndCondBlind": 0}
    assert t.members("INope") == {}
    assert t.all_member_names() == ["InsertRib"]
    assert t.iid("IFeatureManager") == "{0000}"


def test_com_type_descriptions_become_vt_codes():
    assert typelib.vt(3) == 3  # VT_I4
    assert typelib.vt((26, (29, 1234))) == 9  # a pointer to an interface: an object
    assert typelib.vt((27, 5)) == 0x2005  # a SAFEARRAY of doubles
    assert typelib.vt((26, 3)) == 0x4003  # a long by reference
    assert typelib.vt(12) == 12  # a VARIANT
