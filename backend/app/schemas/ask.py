from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    method: str | None = Field(
        default=None,
        description="可选：cmtei | baseline；默认环境 ZHIXUE_RETRIEVAL 或 cmtei",
    )
    answer_mode: str | None = Field(
        default=None,
        description=(
            "可选：legacy | ecg；默认环境 ZHIXUE_ANSWER_MODE 或 legacy。"
            "ecg = 校准拒答 + 证据冲突提示（默认关闭，旧客户端不受影响）"
        ),
    )


class EvidenceItem(BaseModel):
    """CMTEI 证据节点（可追溯时间/页/跨模态链）。"""

    node_id: str
    modality: str = Field(..., description="asr | ocr | fused")
    t_start: float = 0
    t_end: float = 0
    page: int | None = None
    text: str = ""
    score: float = 0
    lex: float = 0
    temp: float = 0
    xmodal: float = 0
    chain: list[str] = Field(default_factory=list)


class AskResponse(BaseModel):
    course_id: str
    answer: str
    sources: list[str] = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(
        default_factory=list,
        description="CMTEI 证据链；baseline 模式可为空",
    )
    retrieval: str = Field(default="cmtei", description="实际使用的检索方式")
    fusion_weights: dict[str, float] = Field(
        default_factory=dict,
        description="AEFW 融合权重 λ",
    )
    abstained: bool = Field(
        default=False,
        description="ECG 模式：是否因证据不足/置信度低而拒答；legacy 恒为 false",
    )
    confidence: float | None = Field(
        default=None,
        description="ECG 模式：温度缩放后的置信度 ∈[0,1]；legacy 为 null",
    )
    sufficiency: float | None = Field(
        default=None,
        description="ECG 模式：证据充分性 ∈[0,1]（式18）；legacy 为 null",
    )
    conflicts: list[dict] = Field(
        default_factory=list,
        description="ECG 模式：讲解(ASR)与课件(OCR)冲突列表；legacy 为空",
    )
