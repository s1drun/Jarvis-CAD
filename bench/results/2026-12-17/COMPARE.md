# CadQuery bench: all runs

Targets from docs/cad-local/PLAN.md: free-form simple at least 10/12, honest no 3/3, no request over 180 s.

| model | prompt | family /10 | simple /12 | harder /5 | honest no /3 | all /30 | first try | median s | max s | over 3 min | minutes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cad-coder-7b | cadcoder | 0/10 | 0/12 | 0/5 | 0/3 | **0/30** | 0 | 12 | 14 | 0 | 5 |
| cad-coder-7b | full | 0/10 | 0/12 | 0/5 | 0/3 | **0/30** | 0 | 0 | 0 | 0 | 0 |
| qwen4-35b-a3b | full | 10/10 | 12/12 | 5/5 | 3/3 | **30/30** | 25 | 7 | 395 | 2 | 22 |
| qwen4-35b-a3b | full no-think | 7/10 | 12/12 | 4/5 | 3/3 | **26/30** | 22 | 4 | 124 | 0 | 8 |
| yuvit-7b | full | 1/10 | 3/12 | 0/5 | 3/3 | **7/30** | 7 | 2 | 17 | 0 | 2 |
| yuvit-7b | yuvit | 1/10 | 4/12 | 0/5 | 0/3 | **5/30** | 5 | 8 | 154 | 0 | 7 |
| qwen4-35b-a3b | full | 10/10 | 12/12 | 5/5 | 3/3 | **30/30** | 28 | 6 | 249 | 1 | 12 |
| qwen4-35b-a3b | full no-think | 8/10 | 12/12 | 4/5 | 3/3 | **27/30** | 20 | 4 | 138 | 0 | 8 |

Runs: one folder per run in this directory.

The model-card prompts (yuvit, cadcoder, bare) never ask for an honest no, so their 'honest no' column is expected to be low.
