from pydantic import BaseModel, Field


class TimelineCue(BaseModel):
    """One subtitle/segment cue on the course timeline."""

    t_start: float = Field(..., ge=0, description="seconds")
    t_end: float = Field(..., ge=0, description="seconds")
    text: str = ""


class TimelineSlide(BaseModel):
    """场景理解页 / PPT 锚点（可含关键帧、OCR、要点概括）。"""

    page: int = Field(..., ge=1)
    t_start: float = Field(..., ge=0)
    title: str = ""
    image_url: str | None = None
    summary: str = ""
    bullets: list[str] = Field(default_factory=list)
    ocr_text: str = ""
    kind: str = Field(default="slide", description="slide | scene（关键帧理解页）")
    t_end: float | None = None


class TimelineIngestRequest(BaseModel):
    """导入外部转写结果（真实视频 ASR 等）到 timeline + CMTEI。"""

    segments: list[dict] = Field(default_factory=list)
    slides: list[dict] | None = None
    message: str | None = "ingested transcript"


class TimelineResponse(BaseModel):
    course_id: str
    status: str = Field(
        ...,
        description="ok | placeholder — placeholder until jobs/multimedia write real cues",
    )
    duration_sec: float = 0
    cues: list[TimelineCue] = Field(default_factory=list)
    slides: list[TimelineSlide] = Field(default_factory=list)
    message: str | None = None
