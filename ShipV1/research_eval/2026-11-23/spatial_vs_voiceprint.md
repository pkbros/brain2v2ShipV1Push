# Spatial physics vs ECAPA on the real research set

3 s windows, 1.5 s hop. Files: 7. Proxy label = ECAPA closed-set argmax over the 9 enrolled subjects (a proxy, not ground truth).

The ARGON score is ONE stereo-fused stream per arm (TDoA + ILD), so the two columns below differ only in which microphone supplied the ECAPA proxy label, not in the spatial score.

| subject | dur s | windows | proxy own (front) | AUC A, proxy=front | AUC A, proxy=top | AUC B, proxy=front | AUC B, proxy=top |
|---|---|---|---|---|---|---|---|
| sub_00012 | 40.25 | 25 | 16/25 | 0.9722 | 0.8772 | 0.9792 | 0.8947 |
| sub_00014 | 42.75 | 27 | 19/27 | 0.9605 | 0.9365 | 0.9605 | 0.9524 |
| sub_00015 | 27.95 | 17 | 11/17 | 0.7879 | 0.8 | 0.7879 | 0.8 |
| sub_00016 | 54.65 | 35 | 18/35 | 0.9935 | 0.9935 | 0.9967 | 0.9967 |
| sub_00017 | 46.15 | 29 | 15/29 | 0.6238 | 0.8833 | 0.6238 | 0.9 |
| sub_00018 | 36.75 | 23 | 5/23 | 0.8889 | 0.8106 | 0.8778 | 0.8106 |
| sub_00019 | 55.3 | 35 | 18/35 | 0.7386 | 0.8533 | 0.7484 | 0.86 |

## Pooled

| arm | proxy from | own windows | other windows | AUC |
|---|---|---|---|---|
| argon_t8_edge_bilateral_0ms | front | 102 | 89 | 0.7614 |
| argon_t8_edge_bilateral_0ms | top | 125 | 66 | 0.8068 |
| argon_anchored_lookahead150ms | front | 102 | 89 | 0.7681 |
| argon_anchored_lookahead150ms | top | 125 | 66 | 0.8149 |

## Pooled, consensus proxy (front and top both pick the wearer)

| arm | own windows | other windows | AUC |
|---|---|---|---|
| argon_t8_edge_bilateral_0ms | 100 | 91 | 0.7585 |
| argon_anchored_lookahead150ms | 100 | 91 | 0.7658 |

AUC here measures whether the spatial score ranks proxy-own windows above proxy-other windows. The proxy can be wrong when the recording is dominated by one other speaker.
