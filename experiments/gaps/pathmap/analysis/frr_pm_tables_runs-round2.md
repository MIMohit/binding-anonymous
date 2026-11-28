Attribution baseline: `bedge-w17`. Cell = attributable false rejects / requests B-edge served = FRR [Wilson 95% CI].

| scenario | B-edge (orig) | D-A (orig) | D-B (orig) | D-A+pm, identity map | D-B+pm, identity map | D-A+pm | D-B+pm |
|---|---|---|---|---|---|---|---|
| S0-identity | 0/68 = 0.0% [0.0, 5.3] | 4/68 = 5.9% [2.3, 14.2] | 4/68 = 5.9% [2.3, 14.2] | 0/68 = 0.0% [0.0, 5.3] | 0/68 = 0.0% [0.0, 5.3] | 0/68 = 0.0% [0.0, 5.3] | 0/68 = 0.0% [0.0, 5.3] |
| S1-strip-prefix | 0/68 = 0.0% [0.0, 5.3] | 68/68 = 100.0% [94.7, 100.0] | 68/68 = 100.0% [94.7, 100.0] | 68/68 = 100.0% [94.7, 100.0] | 68/68 = 100.0% [94.7, 100.0] | 0/68 = 0.0% [0.0, 5.3] | 0/68 = 0.0% [0.0, 5.3] |
| S2-version-rewrite | 0/64 = 0.0% [0.0, 5.7] | 64/64 = 100.0% [94.3, 100.0] | 64/64 = 100.0% [94.3, 100.0] | 64/64 = 100.0% [94.3, 100.0] | 64/64 = 100.0% [94.3, 100.0] | 0/64 = 0.0% [0.0, 5.7] | 0/64 = 0.0% [0.0, 5.7] |
| S3-trailing-slash | 0/68 = 0.0% [0.0, 5.3] | 68/68 = 100.0% [94.7, 100.0] | 68/68 = 100.0% [94.7, 100.0] | 68/68 = 100.0% [94.7, 100.0] | 68/68 = 100.0% [94.7, 100.0] | 68/68 = 100.0% [94.7, 100.0] | 68/68 = 100.0% [94.7, 100.0] |
| S4-pct-id | 0/164 = 0.0% [0.0, 2.3] | 8/164 = 4.9% [2.5, 9.3] | 8/164 = 4.9% [2.5, 9.3] | 0/164 = 0.0% [0.0, 2.3] | 0/164 = 0.0% [0.0, 2.3] | 0/164 = 0.0% [0.0, 2.3] | 0/164 = 0.0% [0.0, 2.3] |
| S5-h2-to-h1 | 0/68 = 0.0% [0.0, 5.3] | 4/68 = 5.9% [2.3, 14.2] | 4/68 = 5.9% [2.3, 14.2] | 0/68 = 0.0% [0.0, 5.3] | 0/68 = 0.0% [0.0, 5.3] | 0/68 = 0.0% [0.0, 5.3] | 0/68 = 0.0% [0.0, 5.3] |
| ALL | 0/500 = 0.0% [0.0, 0.8] | 216/500 = 43.2% [38.9, 47.6] | 216/500 = 43.2% [38.9, 47.6] | 200/500 = 40.0% [35.8, 44.4] | 200/500 = 40.0% [35.8, 44.4] | 68/500 = 13.6% [10.9, 16.9] | 68/500 = 13.6% [10.9, 16.9] |

Raw failures (any status>=400 or wrong op, incl. framework 404s) / all requests:

| config | raw |
|---|---|
| B-edge (orig) | 16/516 |
| D-A (orig) | 232/516 |
| D-B (orig) | 232/516 |
| D-A+pm, identity map | 216/516 |
| D-B+pm, identity map | 216/516 |
| D-A+pm | 84/516 |
| D-B+pm | 84/516 |

Per framework (all scenarios):

| framework | B-edge (orig) | D-A (orig) | D-B (orig) | D-A+pm, identity map | D-B+pm, identity map | D-A+pm | D-B+pm |
|---|---|---|---|---|---|---|---|
| fastapi | 0/121 = 0.0% [0.0, 3.1] | 52/121 = 43.0% [34.5, 51.9] | 52/121 = 43.0% [34.5, 51.9] | 50/121 = 41.3% [32.9, 50.2] | 50/121 = 41.3% [32.9, 50.2] | 17/121 = 14.0% [9.0, 21.4] | 17/121 = 14.0% [9.0, 21.4] |
| express | 0/129 = 0.0% [0.0, 2.9] | 52/129 = 40.3% [32.2, 48.9] | 52/129 = 40.3% [32.2, 48.9] | 50/129 = 38.8% [30.8, 47.4] | 50/129 = 38.8% [30.8, 47.4] | 17/129 = 13.2% [8.4, 20.1] | 17/129 = 13.2% [8.4, 20.1] |
| spring | 0/121 = 0.0% [0.0, 3.1] | 52/121 = 43.0% [34.5, 51.9] | 52/121 = 43.0% [34.5, 51.9] | 50/121 = 41.3% [32.9, 50.2] | 50/121 = 41.3% [32.9, 50.2] | 17/121 = 14.0% [9.0, 21.4] | 17/121 = 14.0% [9.0, 21.4] |
| aspnet | 0/129 = 0.0% [0.0, 2.9] | 60/129 = 46.5% [38.1, 55.1] | 60/129 = 46.5% [38.1, 55.1] | 50/129 = 38.8% [30.8, 47.4] | 50/129 = 38.8% [30.8, 47.4] | 17/129 = 13.2% [8.4, 20.1] | 17/129 = 13.2% [8.4, 20.1] |

Attributable false rejects by cause:

| config | scenario | fw | status reason | n |
|---|---|---|---|---|
| D-A+pm, identity map | S1-strip-prefix | aspnet | `401 null` | 17 |
| D-A+pm, identity map | S1-strip-prefix | express | `401 null` | 17 |
| D-A+pm, identity map | S1-strip-prefix | fastapi | `401 null` | 17 |
| D-A+pm, identity map | S1-strip-prefix | spring | `401 null` | 17 |
| D-A+pm, identity map | S2-version-rewrite | aspnet | `401 null` | 16 |
| D-A+pm, identity map | S2-version-rewrite | express | `401 null` | 16 |
| D-A+pm, identity map | S2-version-rewrite | fastapi | `401 null` | 16 |
| D-A+pm, identity map | S2-version-rewrite | spring | `401 null` | 16 |
| D-A+pm, identity map | S3-trailing-slash | aspnet | `401 null` | 17 |
| D-A+pm, identity map | S3-trailing-slash | express | `401 null` | 17 |
| D-A+pm, identity map | S3-trailing-slash | fastapi | `401 null` | 17 |
| D-A+pm, identity map | S3-trailing-slash | spring | `401 null` | 17 |
| D-B+pm, identity map | S1-strip-prefix | aspnet | `401 view_mac_mismatch` | 17 |
| D-B+pm, identity map | S1-strip-prefix | express | `401 view_mac_mismatch` | 17 |
| D-B+pm, identity map | S1-strip-prefix | fastapi | `401 view_mac_mismatch` | 17 |
| D-B+pm, identity map | S1-strip-prefix | spring | `401 view_mac_mismatch` | 17 |
| D-B+pm, identity map | S2-version-rewrite | aspnet | `401 view_mac_mismatch` | 16 |
| D-B+pm, identity map | S2-version-rewrite | express | `401 view_mac_mismatch` | 16 |
| D-B+pm, identity map | S2-version-rewrite | fastapi | `401 view_mac_mismatch` | 16 |
| D-B+pm, identity map | S2-version-rewrite | spring | `401 view_mac_mismatch` | 16 |
| D-B+pm, identity map | S3-trailing-slash | aspnet | `401 view_mac_mismatch` | 17 |
| D-B+pm, identity map | S3-trailing-slash | express | `401 view_mac_mismatch` | 17 |
| D-B+pm, identity map | S3-trailing-slash | fastapi | `401 view_mac_mismatch` | 17 |
| D-B+pm, identity map | S3-trailing-slash | spring | `401 view_mac_mismatch` | 17 |
| D-A+pm | S3-trailing-slash | aspnet | `401 null` | 17 |
| D-A+pm | S3-trailing-slash | express | `401 null` | 17 |
| D-A+pm | S3-trailing-slash | fastapi | `401 null` | 17 |
| D-A+pm | S3-trailing-slash | spring | `401 null` | 17 |
| D-B+pm | S3-trailing-slash | aspnet | `401 view_mac_mismatch` | 17 |
| D-B+pm | S3-trailing-slash | express | `401 view_mac_mismatch` | 17 |
| D-B+pm | S3-trailing-slash | fastapi | `401 view_mac_mismatch` | 17 |
| D-B+pm | S3-trailing-slash | spring | `401 view_mac_mismatch` | 17 |
