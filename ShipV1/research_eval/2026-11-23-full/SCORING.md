# Scoring of the marked lines

Ground truth supplied by the owner after listening. Unmarked lines are the ones the
owner left as "either correct or too mixed to resolve"; they are **not** counted as
errors. `decided` accuracy ignores every `uncertain` output.

| variant | what it is |
|---|---|
| V1 | pipeline as shipped: ARGON, owner-only ECAPA on uncertain lines only |
| V2 | owner-only ECAPA on every line, 2.5 s eligibility gate kept |
| V3 | owner-only ECAPA on every line, no duration gate (experiment) |
| V4 | owner-only ECAPA per speaker cluster, applied to every line of that cluster |

| subject | variant | lines | correct | wrong | abstained | accuracy (all) | accuracy (decided) |
|---|---|---|---|---|---|---|---|
| sub_00012 | V1_A | 16 | 11 | 2 | 3 | 68.8% | 84.6% |
| sub_00012 | V1_B | 16 | 11 | 2 | 3 | 68.8% | 84.6% |
| sub_00012 | V2_A | 16 | 11 | 2 | 3 | 68.8% | 84.6% |
| sub_00012 | V2_B | 16 | 11 | 2 | 3 | 68.8% | 84.6% |
| sub_00012 | V3_A | 16 | 13 | 2 | 1 | 81.2% | 86.7% |
| sub_00012 | V3_B | 16 | 13 | 2 | 1 | 81.2% | 86.7% |
| sub_00012 | V4_A | 16 | 13 | 0 | 3 | 81.2% | 100.0% |
| sub_00012 | V4_B | 16 | 13 | 0 | 3 | 81.2% | 100.0% |
| sub_00014 | V1_A | 19 | 9 | 1 | 9 | 47.4% | 90.0% |
| sub_00014 | V1_B | 19 | 10 | 0 | 9 | 52.6% | 100.0% |
| sub_00014 | V2_A | 19 | 9 | 1 | 9 | 47.4% | 90.0% |
| sub_00014 | V2_B | 19 | 10 | 0 | 9 | 52.6% | 100.0% |
| sub_00014 | V3_A | 19 | 13 | 2 | 4 | 68.4% | 86.7% |
| sub_00014 | V3_B | 19 | 14 | 1 | 4 | 73.7% | 93.3% |
| sub_00014 | V4_A | 19 | 14 | 1 | 4 | 73.7% | 93.3% |
| sub_00014 | V4_B | 19 | 15 | 0 | 4 | 78.9% | 100.0% |
| sub_00018 | V1_A | 16 | 9 | 2 | 5 | 56.2% | 81.8% |
| sub_00018 | V1_B | 16 | 9 | 2 | 5 | 56.2% | 81.8% |
| sub_00018 | V2_A | 16 | 10 | 2 | 4 | 62.5% | 83.3% |
| sub_00018 | V2_B | 16 | 10 | 2 | 4 | 62.5% | 83.3% |
| sub_00018 | V3_A | 16 | 13 | 2 | 1 | 81.2% | 86.7% |
| sub_00018 | V3_B | 16 | 13 | 2 | 1 | 81.2% | 86.7% |
| sub_00018 | V4_A | 16 | 14 | 2 | 0 | 87.5% | 87.5% |
| sub_00018 | V4_B | 16 | 14 | 2 | 0 | 87.5% | 87.5% |
| **all** | **V1_A** | 51 | 29 | 5 | 17 | **56.9%** | **85.3%** |
| **all** | **V1_B** | 51 | 30 | 4 | 17 | **58.8%** | **88.2%** |
| **all** | **V2_A** | 51 | 30 | 5 | 16 | **58.8%** | **85.7%** |
| **all** | **V2_B** | 51 | 31 | 4 | 16 | **60.8%** | **88.6%** |
| **all** | **V3_A** | 51 | 39 | 6 | 6 | **76.5%** | **86.7%** |
| **all** | **V3_B** | 51 | 40 | 5 | 6 | **78.4%** | **88.9%** |
| **all** | **V4_A** | 51 | 41 | 3 | 7 | **80.4%** | **93.2%** |
| **all** | **V4_B** | 51 | 42 | 2 | 7 | **82.3%** | **95.5%** |

## Marked lines only (the 10 lines where truth is known)

The aggregate table above counts unmarked lines as acceptable, so a variant that fills
them in looks better than it is. This table uses only the lines the owner actually
resolved.

| variant | correct | wrong | abstained |
|---|---|---|---|
| V1_A | 0 | 5 | 5 |
| V1_B | 0 | 4 | 6 |
| V2_A | 0 | 5 | 5 |
| V2_B | 0 | 4 | 6 |
| V3_A | 2 | 6 | 2 |
| V3_B | 2 | 5 | 3 |
| V4_A | 4 | 3 | 3 |
| V4_B | 4 | 2 | 4 |

## Every line the owner marked

`sim top` is the cosine to this participant's own enrollment. `gate` = the line had
enough voiced audio for the pipeline rule. `cluster` is the verdict for its whole
diarized speaker, which is what the shipped pipeline scores.

| subject | # | start | spk | text | truth | sim top | gate | cluster | V1 A | V4 | V1 bucket |
|---|---|---|---|---|---|---|---|---|---|---|---|
| sub_00012 | 1 | 0.0 | spk_1 | Ghanta pehan liya tumne. | other | 0.206 | no | uncertain | uncertain | uncertain | abstained |
| sub_00012 | 9 | 28.5 | spk_1 | Theek hai theek hai, aur kuch? Aur kuch bolna ho? | other | 0.502 | no | uncertain | uncertain | uncertain | abstained |
| sub_00012 | 10 | 31.0 | spk_4 | Main RKGIT college ka chhatra hoon. | owner | 0.070 | no | owner | other | owner | wrong |
| sub_00012 | 13 | 36.3 | spk_4 | Haan, meri height Prateek Sharma se jyada hai. | owner | 0.163 | no | owner | other | owner | wrong |
| sub_00012 | 14 | 38.6 | spk_1 | Theek hai theek hai. | other | 0.310 | no | uncertain | uncertain | uncertain | abstained |
| sub_00014 | 7 | 17.2 | spk_1 | Theek hai, aisa to same mera bhi gaya hai matlab bache baithe hue the. | owner | 0.455 | yes | uncertain | other | other | wrong |
| sub_00014 | 18 | 40.9 | spk_2 | Hain na? | owner | 0.041 | no | owner | uncertain | owner | abstained |
| sub_00018 | 5 | 11.1 | spk_3 | चूतिया गया था। | owner | 0.217 | no | other | other | other | wrong |
| sub_00018 | 6 | 12.9 | spk_3 | डेढ़ घंटा में निकल गए। | owner | 0.099 | no | other | other | other | wrong |
| sub_00018 | 9 | 17.9 | spk_2 | हां, खुशी की लहर दौड़ गई क्लास में हमारे। 3:30 बजे निकलना था, 3:20 पे निकल गए। बढ़िया मज़ा आया पेपर में। | owner | 0.472 | yes | owner | uncertain | owner | abstained |

A "wrong" on both arms is one shared error, not two. "abstained" means the system
said `uncertain` where the owner could still name the speaker.
