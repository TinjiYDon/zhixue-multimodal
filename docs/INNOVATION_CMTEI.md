# 创新点详解：CMTEI + AEFW

> 正式命名，供结项 / 答辩 / 对老师讲述。  
> 实现：`backend/app/services/cmtei_index.py` · `aefw.py` · `agent.py`

## 一句话

提出面向课堂的 **跨模态时序证据索引（CMTEI）** 与 **自适应证据融合权重（AEFW）**：把 ASR 字幕与 PPT/板书页建成带时间边的证据图，用「词法 × 时序邻近 × 跨模态一致」联合检索，并返回可追溯证据链。

## 新在哪里（对照表）

| 对比项 | 常见做法 / 本仓旧版 | **本创新** |
|--------|---------------------|------------|
| 索引单元 | 纯文本 chunk | **EvidenceNode**（modality + 时间窗 + 页号 + 文本 + 跨模态边） |
| 索引结构 | 扁平列表 | **CMTEI 图索引**（ASR/OCR/fused + align 边） |
| 检索 | 子串 / 单通道向量 | **三通道融合** \(s=\lambda_1 lex+\lambda_2 temp+\lambda_3 xmodal\) |
| 模型参数 | 无 / 或整模微调 | **AEFW** 三维融合权重，可在线反馈更新 |
| 输出 | 一段回答 | **answer + sources + evidence 链**（时间/页/对端模态） |

## 公式

节点 \(n\)，问题 \(q\)，权重 \(\lambda\) 由 AEFW 给出：

\[
s(n)=\lambda_{\mathrm{lex}}\cdot\mathrm{lex}(q,n)+\lambda_{\mathrm{temp}}\cdot\mathrm{temp}(n)+\lambda_{\mathrm{xmodal}}\cdot\mathrm{xmodal}(n)
\]

- \(\mathrm{lex}\)：CJK/子串/编辑相似  
- \(\mathrm{temp}\)：相对词法种子时刻的时序邻近（高斯核）  
- \(\mathrm{xmodal}\)：ASR–OCR 对齐边权（来自时间重叠+文本相似）  
- fused 节点：预计算的跨模态拼接证据  

边权对齐复用 `alignment.py` 的综合打分（结项式 7–10）。

## 消融（答辩必做）

| 方法 | 开关 | 预期 |
|------|------|------|
| baseline 子串 | `method=baseline` 或仅 ASR 文本 | 问「梯度下降在哪一页」易脱靶 |
| CMTEI 固定 λ | `method=cmtei`，`ZHIXUE_AEFW_ONLINE=0` | 命中 OCR/fused + 页号 |
| CMTEI+AEFW | 默认线上微调 | 权重随反馈偏移 |

测试：`pytest tests/test_cmtei.py -q`

## API

`POST /api/v1/courses/{id}/ask`

```json
{
  "question": "梯度下降",
  "method": "cmtei"
}
```

响应增量字段：`evidence[]`、`retrieval`、`fusion_weights`（保留 `sources` 兼容）。

## 对老师怎么说

见 [TEACHER_PITCH.md](TEACHER_PITCH.md)。核心句：

> 我们不是提出新的 Whisper，而是提出课堂场景下的 **跨模态时序证据索引** 和 **自适应融合检索**；相对纯文本 RAG，能回答「在哪一页、哪一段时间」，并给出证据链。

## 非声称

- 非 SOTA 端到端多模态大模型  
- 非已上线生产级向量库（pgvector 仍为演进）  
- AEFW 是轻量参数适配，不是千亿参数训练  
