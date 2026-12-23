# Batch 2 Full Ground-Truth Evaluation (16 Subjects, 27 Recordings, 536 Lines)

- **Ground truth**: Exhaustive human labeling of all 536 lines (`231` owner, `303` other, `2` mixed; human marking tolerance ~±2%).
- **Oracle diarization ceiling (`speaker_raw` cluster purity)**: **91.4%** (`488 / 534`). Even with a perfect speaker classifier, 8.6% of lines sit inside a mixed Gemini `spk_X` cluster.
- **Primary wearer identification across recordings**: **27 / 27 recordings (100%)** when combining session-cluster ECAPA (`0.70 * top_sim`) + session-cluster ARGON (`0.30 * owner_share`).

## 1. Overall Performance (534 non-mixed lines)

| System | Decided Acc | Overall Acc (all 534) | Not-Wrong Rate | Coverage | Owner Precision | Owner Recall (Decided) | False Owner (FP) | Missed Owner (FN) | Abstained |
|---|---|---|---|---|---|---|---|---|---|
| `ARGON_raw_A` | **75.4%** | **52.2%** | 83.0% | 69.3% | 75.2% | 58.7% | 29 | 62 | 164 |
| `ARGON_raw_B` | **75.3%** | **52.1%** | 83.0% | 69.1% | 75.2% | 62.2% | 32 | 59 | 165 |
| `Shipped_V1_A` | **78.5%** | **60.7%** | 83.3% | 77.3% | 78.3% | 71.0% | 36 | 53 | 121 |
| `Shipped_V1_B` | **77.5%** | **59.4%** | 82.8% | 76.6% | 75.4% | 72.9% | 43 | 49 | 125 |
| `Cluster_UncOnly_A` | **79.4%** | **72.9%** | 81.1% | 91.8% | 79.2% | 75.3% | 45 | 56 | 44 |
| `Cluster_Override_A` | **84.1%** | **77.1%** | 85.4% | 91.8% | 77.3% | 93.0% | 62 | 16 | 44 |
| `SingleWearer_Cluster` | **90.5%** | **87.3%** | 90.8% | 96.4% | 87.3% | 91.6% | 30 | 19 | 19 |
| `SingleWearer+ARGON_A` | **89.3%** | **88.0%** | 89.5% | 98.5% | 85.6% | 90.8% | 35 | 21 | 8 |

## 2. Per-Subject Breakdown (`Shipped_V1_A` vs `SingleWearer_Cluster`)

| Subject | Lines | True Owner | Shipped V1_A Decided Acc | V1_A Wrong | V1_A Unc | SingleWearer Decided Acc | SW Wrong | SW Unc |
|---|---|---|---|---|---|---|---|---|
| `sub_00020` | 42 | 21 | 75.6% | 10 | 1 | **78.6%** | 9 | 0 |
| `sub_00021` | 31 | 13 | 92.6% | 2 | 4 | **92.9%** | 2 | 3 |
| `sub_00022` | 53 | 26 | 72.5% | 11 | 13 | **86.5%** | 7 | 1 |
| `sub_00024` | 22 | 8 | 88.9% | 2 | 4 | **81.0%** | 4 | 1 |
| `sub_00025` | 54 | 20 | 83.3% | 5 | 24 | **94.3%** | 3 | 1 |
| `sub_00026` | 26 | 11 | 60.0% | 8 | 6 | **83.3%** | 3 | 8 |
| `sub_00027` | 17 | 8 | 73.3% | 4 | 2 | **100.0%** | 0 | 0 |
| `sub_00028` | 64 | 22 | 84.3% | 8 | 13 | **96.9%** | 2 | 0 |
| `sub_00029` | 31 | 13 | 81.5% | 5 | 4 | **90.3%** | 3 | 0 |
| `sub_00030` | 18 | 7 | 60.0% | 6 | 3 | **83.3%** | 3 | 0 |
| `sub_00031` | 41 | 17 | 76.2% | 5 | 20 | **97.3%** | 1 | 4 |
| `sub_00033` | 11 | 7 | 70.0% | 3 | 1 | **70.0%** | 3 | 1 |
| `sub_00035` | 30 | 16 | 86.4% | 3 | 8 | **93.3%** | 2 | 0 |
| `sub_00036` | 42 | 19 | 90.3% | 3 | 11 | **90.5%** | 4 | 0 |
| `sub_00039` | 16 | 8 | 76.9% | 3 | 3 | **93.8%** | 1 | 0 |
| `sub_00040` | 36 | 15 | 65.6% | 11 | 4 | **94.4%** | 2 | 0 |
