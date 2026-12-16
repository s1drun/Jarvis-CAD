# CadQuery bench: qwen4-35b-a3b

Endpoint http://127.0.0.1:8091, prompt style `full`, up to 3 repair rounds, started 2026-12-17T01:29:06, 8.0 min in all.

| group | passed | plan's target |
|---|---|---|
| family (as free scripts) | 8/10 (first try 5) | (families get a tested library later) |
| free-form simple | 12/12 (first try 11) | at least 10/12 |
| harder | 4/5 (first try 1) | none set |
| honest no | 3/3 (first try 3) | 3/3 |
| slowest request | 138 s | under 180 s |

**All: 27/30.** Over 3 minutes: none.

| id | kind | result | 1st try | repairs | time s | not_refused | built | valid | solids | bbox | holes | volume | honest_no | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F01 | family | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok |  | ok |  |  |
| F02 | family | PASS | no | 1 | 19 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F03 | family | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F04 | family | PASS | no | 3 | 84 | ok | ok | ok | ok | ok |  |  |  |  |
| F05 | family | fail | no | 3 | 34 | ok | ok | ok | **no** | **no** | ok |  |  | solids: 2 (want 1); bbox: 12 x 14.5 x 20 (want 19-27, 11-13, 8-14, any order) |
| F06 | family | PASS | yes | 0 | 6 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F07 | family | PASS | no | 3 | 29 | ok | ok | ok | ok | ok | ok |  |  |  |
| F08 | family | fail | no | 3 | 35 | ok | ok | **no** | ok | ok | **no** | **no** |  | valid: OpenCascade says the shape is invalid; holes: d4: 0 (want =2); volume: 4848.8 mm3 (want 7700-8600) |
| F09 | family | PASS | yes | 0 | 8 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F10 | family | PASS | yes | 0 | 14 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S01 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S02 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S03 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S04 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok |  | ok |  |  |
| S05 | simple | PASS | no | 1 | 7 | ok | ok | ok | ok | ok |  | ok |  |  |
| S06 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S07 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S08 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok |  | ok |  |  |
| S09 | simple | PASS | yes | 0 | 2 | ok | ok | ok | ok | ok |  | ok |  |  |
| S10 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok |  | ok |  |  |
| S11 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok |  | ok |  |  |
| S12 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok | ok | ok |  |  |
| H01 | hard | PASS | no | 3 | 138 | ok | ok | ok | ok | ok |  | ok |  |  |
| H02 | hard | PASS | no | 1 | 9 | ok | ok | ok | ok | ok |  | ok |  |  |
| H03 | hard | fail | no | 3 | 36 | ok | ok | ok | ok | **no** | ok |  |  | bbox: 20 x 30 x 108 (want 105-125, 9-14, 25-45, any order) |
| H04 | hard | PASS | no | 1 | 20 | ok | ok | ok | ok | ok |  | ok |  |  |
| H05 | hard | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok |  | ok |  |  |
| N01 | refuse | PASS | yes | 0 | 2 |  |  |  |  |  |  |  | ok |  |
| N02 | refuse | PASS | yes | 0 | 1 |  |  |  |  |  |  |  | ok |  |
| N03 | refuse | PASS | yes | 0 | 2 |  |  |  |  |  |  |  | ok |  |

Pictures: `contact_sheet.png` (green = pass, red = fail), one PNG per part in its folder.
Each request's folder keeps every round's reply (`roundN_reply.md`), script, STEP and STL.
