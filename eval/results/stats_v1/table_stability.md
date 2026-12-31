# 表 7：多 seed 稳定性

点估计不受 seed 影响；下表只报 CI 端点在 1, 7, 13, 42, 101 五个 seed（各 B=1000 次重采样）下的**极差**。

判读：极差 < 1pp → CI 稳健；1–3pp → 一般，引用时给区间而非单点；
> 3pp → CI 本身不稳定，该格子的"显著/不显著"结论不可靠。全量数据见 `stability.json`。

| 数据集 | 系统 | 指标 | n | CI 下限极差 | CI 上限极差 | 稳健性 |
| --- | --- | --- | --- | --- | --- | --- |
| v06 | b4 | AnsAcc | 131 | 0.00pp | 1.53pp | 一般 |
| v06 | b4 | tIoU@0.3 | 131 | 1.53pp | 0.76pp | 一般 |
| v06 | b4 | PageAcc@1 | 131 | 0.00pp | 0.00pp | 稳健 |
| v06 | b4 | ECR | 131 | 1.53pp | 0.76pp | 一般 |
| v06 | b4 | charF1 | 131 | 0.27pp | 0.16pp | 稳健 |
| v06 | b5_legacy | AnsAcc | 131 | 0.76pp | 0.76pp | 稳健 |
| v06 | b5_legacy | tIoU@0.3 | 131 | 0.76pp | 0.76pp | 稳健 |
| v06 | b5_legacy | PageAcc@1 | 131 | 0.76pp | 0.76pp | 稳健 |
| v06 | b5_legacy | ECR | 131 | 0.75pp | 1.14pp | 一般 |
| v06 | b5_legacy | charF1 | 131 | 0.09pp | 0.11pp | 稳健 |
| v06 | b5_prf | AnsAcc | 131 | 0.76pp | 0.00pp | 稳健 |
| v06 | b5_prf | tIoU@0.3 | 131 | 0.76pp | 0.76pp | 稳健 |
| v06 | b5_prf | PageAcc@1 | 131 | 0.76pp | 0.76pp | 稳健 |
| v06 | b5_prf | ECR | 131 | 0.00pp | 0.00pp | 稳健 |
| v06 | b5_prf | charF1 | 131 | 0.21pp | 0.22pp | 稳健 |
| v06 | b5_prf_learned | AnsAcc | 131 | 0.02pp | 0.74pp | 稳健 |
| v06 | b5_prf_learned | tIoU@0.3 | 131 | 0.76pp | 0.76pp | 稳健 |
| v06 | b5_prf_learned | PageAcc@1 | 131 | 0.76pp | 0.02pp | 稳健 |
| v06 | b5_prf_learned | ECR | 131 | 0.76pp | 0.00pp | 稳健 |
| v06 | b5_prf_learned | charF1 | 131 | 0.15pp | 0.16pp | 稳健 |
| long_union | b4 | AnsAcc | 55 | 1.82pp | 0.05pp | 一般 |
| long_union | b4 | tIoU@0.3 | 55 | 1.82pp | 0.00pp | 一般 |
| long_union | b4 | PageAcc@1 | 55 | 0.00pp | 0.00pp | 稳健 |
| long_union | b4 | ECR | 55 | 1.82pp | 0.00pp | 一般 |
| long_union | b4 | charF1 | 55 | 0.10pp | 0.36pp | 稳健 |
| long_union | b5_legacy | AnsAcc | 55 | 0.00pp | 0.00pp | 稳健 |
| long_union | b5_legacy | tIoU@0.3 | 55 | 0.00pp | 1.82pp | 一般 |
| long_union | b5_legacy | PageAcc@1 | 55 | 0.00pp | 0.00pp | 稳健 |
| long_union | b5_legacy | ECR | 55 | 1.82pp | 1.82pp | 一般 |
| long_union | b5_legacy | charF1 | 55 | 0.09pp | 0.07pp | 稳健 |
| long_union | b5_prf | AnsAcc | 55 | 1.82pp | 1.82pp | 一般 |
| long_union | b5_prf | tIoU@0.3 | 55 | 0.00pp | 0.00pp | 稳健 |
| long_union | b5_prf | PageAcc@1 | 55 | 1.77pp | 1.82pp | 一般 |
| long_union | b5_prf | ECR | 55 | 0.00pp | 1.82pp | 一般 |
| long_union | b5_prf | charF1 | 55 | 0.05pp | 0.17pp | 稳健 |
| long_union | b5_prf_learned | AnsAcc | 55 | 1.82pp | 1.82pp | 一般 |
| long_union | b5_prf_learned | tIoU@0.3 | 55 | 0.00pp | 0.00pp | 稳健 |
| long_union | b5_prf_learned | PageAcc@1 | 55 | 1.82pp | 0.00pp | 一般 |
| long_union | b5_prf_learned | ECR | 55 | 0.00pp | 1.82pp | 一般 |
| long_union | b5_prf_learned | charF1 | 55 | 0.09pp | 0.12pp | 稳健 |
| long_canon | b5_prf | AnsAcc | 55 | 1.82pp | 1.82pp | 一般 |
| long_canon | b5_prf | tIoU@0.3 | 55 | 0.00pp | 0.00pp | 稳健 |
| long_canon | b5_prf | PageAcc@1 | 55 | 1.77pp | 0.05pp | 一般 |
| long_canon | b5_prf | ECR | 55 | 0.00pp | 1.82pp | 一般 |
| long_canon | b5_prf | charF1 | 55 | 0.12pp | 0.16pp | 稳健 |
| long_canon | b5_prf_learned | AnsAcc | 55 | 1.82pp | 1.82pp | 一般 |
| long_canon | b5_prf_learned | tIoU@0.3 | 55 | 0.00pp | 0.00pp | 稳健 |
| long_canon | b5_prf_learned | PageAcc@1 | 55 | 1.82pp | 0.00pp | 一般 |
| long_canon | b5_prf_learned | ECR | 55 | 0.00pp | 1.82pp | 一般 |
| long_canon | b5_prf_learned | charF1 | 55 | 0.15pp | 0.07pp | 稳健 |
| long_alias | b5_prf | AnsAcc | 55 | 1.82pp | 1.82pp | 一般 |
| long_alias | b5_prf | tIoU@0.3 | 55 | 0.00pp | 1.77pp | 一般 |
| long_alias | b5_prf | PageAcc@1 | 55 | 1.82pp | 1.82pp | 一般 |
| long_alias | b5_prf | ECR | 55 | 1.77pp | 1.82pp | 一般 |
| long_alias | b5_prf | charF1 | 55 | 0.13pp | 0.08pp | 稳健 |
| long_alias | b5_prf_learned | AnsAcc | 55 | 1.82pp | 1.82pp | 一般 |
| long_alias | b5_prf_learned | tIoU@0.3 | 55 | 0.00pp | 1.77pp | 一般 |
| long_alias | b5_prf_learned | PageAcc@1 | 55 | 1.77pp | 0.00pp | 一般 |
| long_alias | b5_prf_learned | ECR | 55 | 0.00pp | 1.82pp | 一般 |
| long_alias | b5_prf_learned | charF1 | 55 | 0.08pp | 0.13pp | 稳健 |

所有格子 CI 的 seed 极差 < 3pp（但仍不等于结论稳健——见 MDE 表）。

## 配对 Δ 的 seed 波动（相对 b5_prf）

| 数据集 | 对比 | 指标 | n 对 | Δ | CI 下限极差 | CI 上限极差 | 稳健性 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v06 | b4_vs_b5_prf | AnsAcc | 131 | -16.8pp | 0.76pp | 0.76pp | 稳健 |
| v06 | b4_vs_b5_prf | tIoU@0.3 | 131 | -36.6pp | 0.00pp | 0.76pp | 稳健 |
| v06 | b4_vs_b5_prf | PageAcc@1 | 131 | -67.2pp | 0.76pp | 0.76pp | 稳健 |
| v06 | b4_vs_b5_prf | ECR | 131 | -61.8pp | 1.53pp | 0.77pp | 一般 |
| v06 | b4_vs_b5_prf | charF1 | 131 | -2.8pp | 0.14pp | 0.31pp | 稳健 |
| v06 | b5_legacy_vs_b5_prf | AnsAcc | 131 | -19.1pp | 0.76pp | 0.76pp | 稳健 |
| v06 | b5_legacy_vs_b5_prf | tIoU@0.3 | 131 | -44.3pp | 0.76pp | 1.53pp | 一般 |
| v06 | b5_legacy_vs_b5_prf | PageAcc@1 | 131 | -45.8pp | 1.53pp | 0.76pp | 一般 |
| v06 | b5_legacy_vs_b5_prf | ECR | 131 | -36.6pp | 0.77pp | 0.76pp | 稳健 |
| v06 | b5_legacy_vs_b5_prf | charF1 | 131 | -1.5pp | 0.12pp | 0.09pp | 稳健 |
| v06 | b5_prf_learned_vs_b5_prf | AnsAcc | 131 | -0.8pp | 0.00pp | 0.00pp | 稳健 |
| v06 | b5_prf_learned_vs_b5_prf | tIoU@0.3 | 131 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| v06 | b5_prf_learned_vs_b5_prf | PageAcc@1 | 131 | +15.3pp | 0.76pp | 0.00pp | 稳健 |
| v06 | b5_prf_learned_vs_b5_prf | ECR | 131 | -5.3pp | 0.76pp | 0.76pp | 稳健 |
| v06 | b5_prf_learned_vs_b5_prf | charF1 | 131 | +0.5pp | 0.08pp | 0.05pp | 稳健 |
| long_union | b4_vs_b5_prf | AnsAcc | 55 | -9.1pp | 1.82pp | 1.82pp | 一般 |
| long_union | b4_vs_b5_prf | tIoU@0.3 | 55 | -20.0pp | 1.77pp | 1.82pp | 一般 |
| long_union | b4_vs_b5_prf | PageAcc@1 | 55 | -9.1pp | 1.82pp | 1.77pp | 一般 |
| long_union | b4_vs_b5_prf | ECR | 55 | -29.1pp | 1.82pp | 1.82pp | 一般 |
| long_union | b4_vs_b5_prf | charF1 | 55 | -1.4pp | 0.15pp | 0.13pp | 稳健 |
| long_union | b5_legacy_vs_b5_prf | AnsAcc | 55 | -14.5pp | 0.00pp | 1.82pp | 一般 |
| long_union | b5_legacy_vs_b5_prf | tIoU@0.3 | 55 | -38.2pp | 1.82pp | 1.82pp | 一般 |
| long_union | b5_legacy_vs_b5_prf | PageAcc@1 | 55 | -5.5pp | 1.82pp | 0.00pp | 一般 |
| long_union | b5_legacy_vs_b5_prf | ECR | 55 | -41.8pp | 1.82pp | 0.05pp | 一般 |
| long_union | b5_legacy_vs_b5_prf | charF1 | 55 | -1.7pp | 0.13pp | 0.14pp | 稳健 |
| long_union | b5_prf_learned_vs_b5_prf | AnsAcc | 55 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| long_union | b5_prf_learned_vs_b5_prf | tIoU@0.3 | 55 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| long_union | b5_prf_learned_vs_b5_prf | PageAcc@1 | 55 | +9.1pp | 0.00pp | 1.82pp | 一般 |
| long_union | b5_prf_learned_vs_b5_prf | ECR | 55 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| long_union | b5_prf_learned_vs_b5_prf | charF1 | 55 | +0.2pp | 0.03pp | 0.02pp | 稳健 |
| long_canon | b5_prf_learned_vs_b5_prf | AnsAcc | 55 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| long_canon | b5_prf_learned_vs_b5_prf | tIoU@0.3 | 55 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| long_canon | b5_prf_learned_vs_b5_prf | PageAcc@1 | 55 | +3.6pp | 0.00pp | 0.00pp | 稳健 |
| long_canon | b5_prf_learned_vs_b5_prf | ECR | 55 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| long_canon | b5_prf_learned_vs_b5_prf | charF1 | 55 | +0.1pp | 0.04pp | 0.03pp | 稳健 |
| long_alias | b5_prf_learned_vs_b5_prf | AnsAcc | 55 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| long_alias | b5_prf_learned_vs_b5_prf | tIoU@0.3 | 55 | +0.0pp | 0.00pp | 0.00pp | 稳健 |
| long_alias | b5_prf_learned_vs_b5_prf | PageAcc@1 | 55 | +1.8pp | 0.00pp | 0.00pp | 稳健 |
| long_alias | b5_prf_learned_vs_b5_prf | ECR | 55 | -1.8pp | 0.00pp | 0.00pp | 稳健 |
| long_alias | b5_prf_learned_vs_b5_prf | charF1 | 55 | +0.1pp | 0.03pp | 0.03pp | 稳健 |

