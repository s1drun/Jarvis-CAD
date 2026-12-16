# CadQuery bench: yuvit-7b

Endpoint http://127.0.0.1:8091, prompt style `full`, up to 3 repair rounds, started 2026-12-17T01:06:47, 2.5 min in all.

| group | passed | plan's target |
|---|---|---|
| family (as free scripts) | 1/10 (first try 1) | (families get a tested library later) |
| free-form simple | 3/12 (first try 3) | at least 10/12 |
| harder | 0/5 (first try 0) | none set |
| honest no | 3/3 (first try 3) | 3/3 |
| slowest request | 17 s | under 180 s |

**All: 7/30.** Over 3 minutes: none.

| id | kind | result | 1st try | repairs | time s | not_refused | built | valid | solids | bbox | holes | volume | honest_no | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F01 | family | fail | no | 3 | 10 | ok | **no** |  |  |  |  |  |  | built: Traceback (script lines only):   File "part.py", line 6     .faces(">Z").shell(-2) Standard_ConstructionError:  |
| F02 | family | fail | no | 3 | 16 | ok | ok | ok | ok | **no** | **no** | ok |  | bbox: 40 x 60 x 65 (want 40 x 60 x 60 +-1); holes: d5: 0 (want =4) |
| F03 | family | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F04 | family | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| F05 | family | fail | no | 3 | 10 | ok | ok | ok | ok | **no** | **no** |  |  | bbox: 4.5 x 13.8 x 21.8 (want 19-27, 11-13, 8-14, any order); holes: d3.5: 0 (want =1); d6: 0 (want >=1) |
| F06 | family | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| F07 | family | fail | no | 3 | 14 | ok | ok | ok | **no** | **no** | **no** |  |  | solids: 2 (want 1); bbox: 19 x 40 x 60 (want 39-41, 59-70, 28-35, any order); holes: d4: 4 (want =2) |
| F08 | family | fail | no | 3 | 10 | ok | ok | ok | ok | **no** | **no** | **no** |  | bbox: 25 x 30 x 50 (want 25 x 30 x 56 +-1); holes: d4: 0 (want =2); volume: 36403.2 mm3 (want 7700-8600) |
| F09 | family | fail | no | 3 | 17 | ok | ok | ok | ok | ok | **no** | **no** |  | holes: d2.5: 0 (want =4); volume: 77250 mm3 (want 53000-59000) |
| F10 | family | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| S01 | simple | fail | no | 1 | 2 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| S02 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S03 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S04 | simple | fail | no | 3 | 8 | ok | **no** |  |  |  |  |  |  | built:   File "part.py", line 3     result = cq.Workplane("XY").rect(40, 40).extrude(100).faces(">Z").workplane().rect(34, 34).cut() TypeError: Workplane.cut() missing 1 required positional argument: 'toCut' |
| S05 | simple | fail | no | 3 | 9 | ok | ok | ok | ok | ok |  | **no** |  | volume: 60753.3 mm3 (want 63500-64500) |
| S06 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S07 | simple | fail | no | 3 | 8 | ok | ok | ok | ok | **no** | ok | **no** |  | bbox: 13 x 15 x 20 (want 20 x 30 x 34.6 +-0.5); volume: 660.9 mm3 (want 13100-13550) |
| S08 | simple | fail | no | 3 | 8 | ok | **no** |  |  |  |  |  |  | built:  "part.py", line 3     result = cq.Workplane("XY").box(50, 50, 50).edges("/Z").fillet(5).edges("/Y").fillet(5).edges("/X").fillet(5) Standard_Failure: There are no suitable edges for chamfer or fillet |
| S09 | simple | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| S10 | simple | fail | no | 3 | 8 | ok | **no** |  |  |  |  |  |  | built: Traceback (script lines only):   File "part.py", line 6     .faces(">Z").workplane().rect(40, 20).cut() TypeError: Workplane.cut() missing 1 required positional argument: 'toCut' |
| S11 | simple | fail | no | 3 | 9 | ok | ok | ok | ok | **no** |  | **no** |  | bbox: 20 x 55 x 80 (want 20 x 60 x 80 +-0.5); volume: 34000 mm3 (want 35700-36300) |
| S12 | simple | fail | no | 3 | 9 | ok | ok | ok | ok | ok | **no** | ok |  | holes: d22: 1 (want =1); d3.2: 4 (want =4), pattern 22.5 x 22.5 (want 45 x 45) |
| H01 | hard | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| H02 | hard | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| H03 | hard | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| H04 | hard | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| H05 | hard | fail | no | 0 | 0 | **no** | **no** |  |  |  |  |  |  | not_refused: said no to a buildable part; built: no part |
| N01 | refuse | PASS | yes | 0 | 0 |  |  |  |  |  |  |  | ok |  |
| N02 | refuse | PASS | yes | 0 | 0 |  |  |  |  |  |  |  | ok |  |
| N03 | refuse | PASS | yes | 0 | 0 |  |  |  |  |  |  |  | ok |  |

Pictures: `contact_sheet.png` (green = pass, red = fail), one PNG per part in its folder.
Each request's folder keeps every round's reply (`roundN_reply.md`), script, STEP and STL.
