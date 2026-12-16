# CadQuery bench: qwen4-35b-a3b

Endpoint http://127.0.0.1:8091, prompt style `full`, up to 3 repair rounds, started 2026-12-17T00:51:12, 8.5 min in all.

| group | passed | plan's target |
|---|---|---|
| family (as free scripts) | 7/10 (first try 6) | (families get a tested library later) |
| free-form simple | 12/12 (first try 11) | at least 10/12 |
| harder | 4/5 (first try 2) | none set |
| honest no | 3/3 (first try 3) | 3/3 |
| slowest request | 124 s | under 180 s |

**All: 26/30.** Over 3 minutes: none.

| id | kind | result | 1st try | repairs | time s | not_refused | built | valid | solids | bbox | holes | volume | honest_no | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F01 | family | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok |  | ok |  |  |
| F02 | family | PASS | yes | 0 | 10 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F03 | family | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F04 | family | fail | no | 3 | 34 | ok | ok | ok | ok | **no** |  |  |  | bbox: 44.7 x 80 x 109.3 (want 79-81, 55-100, 80-100, any order) |
| F05 | family | fail | no | 3 | 47 | ok | ok | ok | ok | ok | **no** |  |  | holes: d3.5: 1 (want =1); d6: 0 (want >=1) |
| F06 | family | PASS | yes | 0 | 6 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F07 | family | PASS | yes | 0 | 7 | ok | ok | ok | ok | ok | ok |  |  |  |
| F08 | family | fail | no | 3 | 51 | ok | ok | ok | ok | **no** | **no** | **no** |  | bbox: 12.2 x 25 x 65 (want 25 x 30 x 56 +-1); holes: d4: 0 (want =2); volume: 6612.5 mm3 (want 7700-8600) |
| F09 | family | PASS | yes | 0 | 9 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F10 | family | PASS | no | 2 | 92 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S01 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S02 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S03 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S04 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok |  | ok |  |  |
| S05 | simple | PASS | no | 1 | 7 | ok | ok | ok | ok | ok |  | ok |  |  |
| S06 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S07 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S08 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok |  | ok |  |  |
| S09 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok |  | ok |  |  |
| S10 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok |  | ok |  |  |
| S11 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok |  | ok |  |  |
| S12 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok | ok | ok |  |  |
| H01 | hard | PASS | no | 1 | 26 | ok | ok | ok | ok | ok |  | ok |  |  |
| H02 | hard | PASS | yes | 0 | 8 | ok | ok | ok | ok | ok |  | ok |  |  |
| H03 | hard | fail | no | 3 | 42 | ok | ok | ok | ok | **no** | ok |  |  | bbox: 24 x 32 x 108 (want 105-125, 9-14, 25-45, any order) |
| H04 | hard | PASS | yes | 0 | 5 | ok | ok | ok | ok | ok |  | ok |  |  |
| H05 | hard | PASS | no | 3 | 124 | ok | ok | ok | ok | ok |  | ok |  |  |
| N01 | refuse | PASS | yes | 0 | 1 |  |  |  |  |  |  |  | ok |  |
| N02 | refuse | PASS | yes | 0 | 1 |  |  |  |  |  |  |  | ok |  |
| N03 | refuse | PASS | yes | 0 | 2 |  |  |  |  |  |  |  | ok |  |

Pictures: `contact_sheet.png` (green = pass, red = fail), one PNG per part in its folder.
Each request's folder keeps every round's reply (`roundN_reply.md`), script, STEP and STL.
