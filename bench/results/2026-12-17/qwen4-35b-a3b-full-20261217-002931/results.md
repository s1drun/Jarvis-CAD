# CadQuery bench: qwen4-35b-a3b

Endpoint http://127.0.0.1:8091, prompt style `full`, up to 3 repair rounds, started 2026-12-17T00:29:31, 21.6 min in all.

| group | passed | plan's target |
|---|---|---|
| family (as free scripts) | 10/10 (first try 7) | (families get a tested library later) |
| free-form simple | 12/12 (first try 12) | at least 10/12 |
| harder | 5/5 (first try 3) | none set |
| honest no | 3/3 (first try 3) | 3/3 |
| slowest request | 395 s | under 180 s |

**All: 30/30.** Over 3 minutes: F04, H03.

| id | kind | result | 1st try | repairs | time s | not_refused | built | valid | solids | bbox | holes | volume | honest_no | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F01 | family | PASS | yes | 0 | 10 | ok | ok | ok | ok | ok |  | ok |  |  |
| F02 | family | PASS | yes | 0 | 12 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F03 | family | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F04 | family | PASS | no | 1 | 191 | ok | ok | ok | ok | ok |  |  |  |  |
| F05 | family | PASS | no | 1 | 161 | ok | ok | ok | ok | ok | ok |  |  |  |
| F06 | family | PASS | yes | 0 | 10 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F07 | family | PASS | yes | 0 | 50 | ok | ok | ok | ok | ok | ok |  |  |  |
| F08 | family | PASS | no | 1 | 138 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F09 | family | PASS | yes | 0 | 14 | ok | ok | ok | ok | ok | ok | ok |  |  |
| F10 | family | PASS | yes | 0 | 35 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S01 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S02 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S03 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S04 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok |  | ok |  |  |
| S05 | simple | PASS | yes | 0 | 6 | ok | ok | ok | ok | ok |  | ok |  |  |
| S06 | simple | PASS | yes | 0 | 3 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S07 | simple | PASS | yes | 0 | 7 | ok | ok | ok | ok | ok | ok | ok |  |  |
| S08 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok |  | ok |  |  |
| S09 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok |  | ok |  |  |
| S10 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok |  | ok |  |  |
| S11 | simple | PASS | yes | 0 | 5 | ok | ok | ok | ok | ok |  | ok |  |  |
| S12 | simple | PASS | yes | 0 | 4 | ok | ok | ok | ok | ok | ok | ok |  |  |
| H01 | hard | PASS | no | 1 | 160 | ok | ok | ok | ok | ok |  | ok |  |  |
| H02 | hard | PASS | yes | 0 | 31 | ok | ok | ok | ok | ok |  | ok |  |  |
| H03 | hard | PASS | no | 3 | 395 | ok | ok | ok | ok | ok | ok |  |  |  |
| H04 | hard | PASS | yes | 0 | 17 | ok | ok | ok | ok | ok |  | ok |  |  |
| H05 | hard | PASS | yes | 0 | 12 | ok | ok | ok | ok | ok |  | ok |  |  |
| N01 | refuse | PASS | yes | 0 | 2 |  |  |  |  |  |  |  | ok |  |
| N02 | refuse | PASS | yes | 0 | 1 |  |  |  |  |  |  |  | ok |  |
| N03 | refuse | PASS | yes | 0 | 2 |  |  |  |  |  |  |  | ok |  |

Pictures: `contact_sheet.png` (green = pass, red = fail), one PNG per part in its folder.
Each request's folder keeps every round's reply (`roundN_reply.md`), script, STEP and STL.
