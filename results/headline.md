# Headline results

| metric | this reproduction | paper (GLSVLSI '22) |
|:--|--:|--:|
| configurations | 20 | 10 |
| all HT signals inside SS-COTD | 20 / 20 | 10 / 10 |
| HT detected (>=1 signal in a final cluster) | 15 / 20 | 10 / 10 |
| mean SS-COTD size | 5976 | 3192 |
| mean SS-COTD FPR | **98.29%** | 98.43% |
| mean last-round size | 409 | 180 |
| mean last-round cluster FPR | **2.03%** | 3.40% |
| ... nets-only ground truth | 2.06% | - |
| suspicious-set reduction | 14.6x | 17.7x |
| mean initial-SS time | 0.54 s | 3-47 s |
| mean GNJ time | 11.1 s | 250-3300 s |
| GNJ time vs \|SS\| linear fit | r = 0.502 | 'strong linear relationship' |

## Per-cluster FPR, ours vs the paper

| cluster | Top | High | Moderate | Fair | Low | mean |
|:--|--:|--:|--:|--:|--:|--:|
| ours | 1.14% | 1.99% | 2.20% | 1.66% | 3.17% | 2.03% |
| paper | 4.04% | 4.23% | 4.32% | 2.83% | 1.60% | 3.40% |
