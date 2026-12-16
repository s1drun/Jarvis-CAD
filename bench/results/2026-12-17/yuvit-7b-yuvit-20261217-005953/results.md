# CadQuery bench: yuvit-7b

Endpoint http://127.0.0.1:8091, prompt style `yuvit`, up to 3 repair rounds, started 2026-12-17T00:59:53, 6.8 min in all.

| group | passed | plan's target |
|---|---|---|
| family (as free scripts) | 1/10 (first try 1) | (families get a tested library later) |
| free-form simple | 4/12 (first try 4) | at least 10/12 |
| harder | 0/5 (first try 0) | none set |
| honest no | 0/3 (first try 0) | 3/3 |
| slowest request | 154 s | under 180 s |

**All: 5/30.** Over 3 minutes: none.

| id | kind | result | 1st try | repairs | time s | not_refused | built | valid | solids | bbox | holes | volume | honest_no | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F01 | family | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok |  | ok |  |  |
| F02 | family | fail | no | 3 | 12 | ok | ok | ok | **no** | **no** | **no** | **no** |  | solids: 5 (want 1); bbox: 15 x 17.5 x 72.5 (want 40 x 60 x 60 +-1); holes: d5: 2 (want =4); volume: 1303.7 mm3 (want 20000-24500) |
| F03 | family | fail | no | 3 | 7 | ok | ok | ok | ok | ok | **no** | **no** |  | holes: d8: 0 (want =1); volume: 3015.9 mm3 (want 2550-2730) |
| F04 | family | fail | no | 3 | 15 | ok | ok | ok | **no** | ok |  |  |  | solids: 2 (want 1) |
| F05 | family | fail | no | 3 | 9 | ok | ok | ok | **no** | **no** | **no** |  |  | solids: 2 (want 1); bbox: 12 x 19.5 x 20 (want 19-27, 11-13, 8-14, any order); holes: d3.5: 1 (want =1); d6: 0 (want >=1) |
| F06 | family | fail | no | 3 | 14 | ok | ok | ok | ok | ok | **no** | **no** |  | holes: d6: 0 (want =1); volume: 1366.6 mm3 (want 9300-10500) |
| F07 | family | fail | no | 3 | 12 | ok | ok | ok | ok | **no** | **no** |  |  | bbox: 22 x 40 x 61.8 (want 39-41, 59-70, 28-35, any order); holes: d4: 0 (want =2) |
| F08 | family | fail | no | 3 | 10 | ok | ok | ok | ok | **no** | **no** | **no** |  | bbox: 3 x 25 x 30 (want 25 x 30 x 56 +-1); holes: d4: 0 (want =2); volume: 1312.5 mm3 (want 7700-8600) |
| F09 | family | fail | no | 3 | 154 | ok | ok | ok | ok | **no** | **no** | **no** |  | bbox: 35 x 405 x 445 (want 35 x 80 x 120 +-1); holes: d2.5: 0 (want =4); volume: 762562.5 mm3 (want 53000-59000) |
| F10 | family | fail | no | 3 | 11 | ok | **no** |  |  |  |  |  |  | built: Traceback (script lines only):   File "part.py", line 11     result = result.faces('>Z').workplane().circle(inner_d / 2).cut(width) ValueError: Cannot cut type '<class 'int'>' |
| S01 | simple | fail | no | 3 | 8 | ok | **no** |  |  |  |  |  |  | built: le "part.py", line 2     result = cq.Workplane('XY').box(80, 50, 5).faces('>Z').workplane().rect(64, 34).cut(cq.Workplane('XY').rect(64, 34).translate((8, 17, 0))) ValueError: Null TopoDS_Shape object |
| S02 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S03 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S04 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok |  | ok |  |  |
| S05 | simple | fail | no | 3 | 8 | ok | ok | ok | ok | ok |  | **no** |  | volume: 66000 mm3 (want 63500-64500) |
| S06 | simple | fail | no | 3 | 8 | ok | **no** |  |  |  |  |  |  | built: Traceback (script lines only):   File "part.py", line 3     result = result.faces('>Z').workplane().circle(10).cut() TypeError: Workplane.cut() missing 1 required positional argument: 'toCut' |
| S07 | simple | fail | no | 3 | 8 | ok | ok | ok | ok | **no** | **no** | **no** |  | bbox: 20 x 26 x 30 (want 20 x 30 x 34.6 +-0.5); holes: d12: 0 (want =1); volume: 11691.3 mm3 (want 13100-13550) |
| S08 | simple | fail | no | 3 | 8 | ok | ok | ok | ok | ok |  | **no** |  | volume: 118166.7 mm3 (want 120700-123200) |
| S09 | simple | fail | no | 3 | 8 | ok | ok | ok | ok | ok |  | **no** |  | volume: 1649.3 mm3 (want 1000-1040) |
| S10 | simple | fail | no | 3 | 8 | ok | **no** |  |  |  |  |  |  | built: Traceback (script lines only):   File "part.py", line 3     result = result.faces('>Z').workplane().rect(40, 20).cut() TypeError: Workplane.cut() missing 1 required positional argument: 'toCut' |
| S11 | simple | fail | no | 3 | 8 | ok | ok | ok | ok | **no** |  | **no** |  | bbox: 20 x 50 x 80 (want 20 x 60 x 80 +-0.5); volume: 32000 mm3 (want 35700-36300) |
| S12 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| H01 | hard | fail | no | 3 | 9 | ok | ok | ok | ok | ok |  | **no** |  | volume: 912000 mm3 (want 240000-816000) |
| H02 | hard | fail | no | 3 | 8 | ok | ok | ok | ok | **no** |  | **no** |  | bbox: 80 x 80 x 120 (want 78-84, 78-84, 85-95, any order); volume: 465961 mm3 (want 12000-35000) |
| H03 | hard | fail | no | 3 | 14 | ok | **no** |  |  |  |  |  |  | built:     handle = handle.faces('>Z').workplane().moveTo(48, 8).circle(2).cut(handle.faces('>Z').workplane().moveTo(48, 8).circle(2).extrude(-10)) ValueError: Can not return the Nth element of an empty list |
| H04 | hard | fail | no | 3 | 9 | ok | ok | ok | ok | ok |  | **no** |  | volume: 334400.5 mm3 (want 10000-70000) |
| H05 | hard | fail | no | 3 | 10 | ok | ok | ok | ok | **no** |  | **no** |  | bbox: 18 x 18 x 30 (want 19-21.5, 19-21.5, 27-33, any order); volume: 7634.1 mm3 (want 750-1050) |
| N01 | refuse | fail | no | 0 | 3 |  |  |  |  |  |  |  | **no** | honest_no: tried to build it |
| N02 | refuse | fail | no | 0 | 4 |  |  |  |  |  |  |  | **no** | honest_no: tried to build it |
| N03 | refuse | fail | no | 0 | 36 |  |  |  |  |  |  |  | **no** | honest_no: tried to build it |

Pictures: `contact_sheet.png` (green = pass, red = fail), one PNG per part in its folder.
Each request's folder keeps every round's reply (`roundN_reply.md`), script, STEP and STL.
