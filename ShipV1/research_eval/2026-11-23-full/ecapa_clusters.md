# Owner-only ECAPA per speaker cluster

One reference per recording: the participant's own enrollment. `top` and `front` are
cosines to that single registration, pooled over every line of the cluster. Owner if
top >= 0.55 and front >= 0.45, other if top < 0.4, otherwise uncertain.

| subject | cluster | voiced s | sim top | sim front | verdict |
|---|---|---|---|---|---|
| sub_00012 | spk_1 | 11.0 | 0.4957 | 0.3897 | uncertain |
| sub_00012 | spk_2 | 0.79 | None | None | insufficient_evidence |
| sub_00012 | spk_3 | 2.38 | None | None | insufficient_evidence |
| sub_00012 | spk_4 | 22.95 | 0.6969 | 0.6403 | owner |
| sub_00014 | spk_1 | 18.11 | 0.4615 | 0.4024 | uncertain |
| sub_00014 | spk_2 | 21.8 | 0.6407 | 0.6803 | owner |
| sub_00015 | spk_1 | 10.43 | 0.6525 | 0.6709 | owner |
| sub_00015 | spk_2 | 5.58 | 0.3386 | 0.3097 | other |
| sub_00015 | spk_3 | 1.73 | None | None | insufficient_evidence |
| sub_00016 | spk_1 | 23.8 | 0.2846 | 0.3002 | other |
| sub_00016 | spk_2 | 23.78 | 0.5319 | 0.5278 | uncertain |
| sub_00017 | spk_1 | 12.38 | 0.5557 | 0.413 | uncertain |
| sub_00017 | spk_2 | 33.36 | 0.5866 | 0.4875 | owner |
| sub_00017 | spk_3 | 9.2 | 0.5341 | 0.475 | uncertain |
| sub_00018 | spk_1 | 11.29 | 0.315 | 0.3229 | other |
| sub_00018 | spk_2 | 19.54 | 0.591 | 0.5543 | owner |
| sub_00018 | spk_3 | 2.9 | 0.2021 | 0.2045 | other |
| sub_00019 | spk_1 | 11.3 | 0.4177 | 0.3935 | uncertain |
| sub_00019 | spk_2 | 32.66 | 0.522 | 0.4983 | uncertain |
| sub_00019 | spk_3 | 5.1 | 0.2701 | 0.3187 | other |
| sub_00019 | spk_4 | 3.1 | 0.2572 | 0.1622 | other |

This is the granularity the shipped pipeline uses: `ecapa_voiceprint` pools by
diarized speaker, so one cluster gets one score and every line in it inherits that
verdict. Per-line scoring is in `lines.csv` (`ecapa_owner_sim_*`).
