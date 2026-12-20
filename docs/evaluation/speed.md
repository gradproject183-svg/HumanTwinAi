# Response times (NFR01, NFR02)

Written by `scripts/measure_speed.py` on 2026-12-20 04:40.

- Computer: 11th Gen Intel(R) Core(TM) i7-1165G7 @ 2.80GHz, 8 threads, 16 GB of memory, Windows 11
- Network: the script ran on the same computer as the backend, so the time a phone needs over Wi-Fi is not included.
- Workload: one user, one request after the other; 40 meals of 3 foods and 40 daily records with their history and twin version.
- Photo model: none (no photos were given)
- Suggestions ended: RELEASED 20

| What | Runs | Median | 95th percentile | Slowest | Target | |
|---|---|---|---|---|---|---|
| Save a meal | 40 | 0.08 s | 0.13 s | 0.18 s | 2 s | met |
| Save a daily record | 40 | 0.06 s | 0.11 s | 0.18 s | 2 s | met |
| Suggest a meal, all checks | 20 | 9.68 s | 10.71 s | 13.16 s | 60 s | met |
| Food analysis: upload, model, matching | not measured | | | | 10 s | |

The target of a suggestion is its timeout; the SRS sets no other one. A failed photo analysis counts with its full time, and the target is only met when every photo gave a result.
