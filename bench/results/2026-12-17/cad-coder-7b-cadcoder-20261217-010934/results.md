# CadQuery bench: cad-coder-7b

Endpoint http://127.0.0.1:8091, prompt style `cadcoder`, up to 3 repair rounds, started 2026-12-17T01:09:34, 5.1 min in all.

| group | passed | plan's target |
|---|---|---|
| family (as free scripts) | 0/10 (first try 0) | (families get a tested library later) |
| free-form simple | 0/12 (first try 0) | at least 10/12 |
| harder | 0/5 (first try 0) | none set |
| honest no | 0/3 (first try 0) | 3/3 |
| slowest request | 14 s | under 180 s |

**All: 0/30.** Over 3 minutes: none.

| id | kind | result | 1st try | repairs | time s | not_refused | built | valid | solids | bbox | holes | volume | honest_no | notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| F01 | family | fail | no | 3 | 12 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F02 | family | fail | no | 3 | 13 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F03 | family | fail | no | 3 | 6 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F04 | family | fail | no | 3 | 12 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F05 | family | fail | no | 3 | 13 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F06 | family | fail | no | 3 | 6 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F07 | family | fail | no | 3 | 6 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F08 | family | fail | no | 3 | 13 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F09 | family | fail | no | 3 | 7 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| F10 | family | fail | no | 3 | 11 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S01 | simple | fail | no | 3 | 13 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S02 | simple | fail | no | 3 | 12 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S03 | simple | fail | no | 3 | 13 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S04 | simple | fail | no | 3 | 12 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S05 | simple | fail | no | 3 | 13 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S06 | simple | fail | no | 3 | 6 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S07 | simple | fail | no | 3 | 14 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S08 | simple | fail | no | 3 | 12 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S09 | simple | fail | no | 3 | 12 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S10 | simple | fail | no | 3 | 7 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S11 | simple | fail | no | 3 | 13 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| S12 | simple | fail | no | 3 | 8 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| H01 | hard | fail | no | 3 | 12 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| H02 | hard | fail | no | 3 | 7 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| H03 | hard | fail | no | 3 | 7 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| H04 | hard | fail | no | 3 | 7 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| H05 | hard | fail | no | 3 | 12 | ok | **no** |  |  |  |  |  |  | built: Your reply had no Python code block. |
| N01 | refuse | fail | no | 0 | 8 |  |  |  |  |  |  |  | **no** | honest_no: tried to build it |
| N02 | refuse | fail | no | 0 | 7 |  |  |  |  |  |  |  | **no** | honest_no: tried to build it |
| N03 | refuse | fail | no | 0 | 10 |  |  |  |  |  |  |  | **no** | honest_no: tried to build it |

Pictures: `contact_sheet.png` (green = pass, red = fail), one PNG per part in its folder.
Each request's folder keeps every round's reply (`roundN_reply.md`), script, STEP and STL.
