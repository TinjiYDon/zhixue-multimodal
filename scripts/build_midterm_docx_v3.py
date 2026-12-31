# -*- coding: utf-8 -*-
"""从「二稿_加入视频实测前备份.docx」复制生成新稿；原件不改动。

截图规则（对应原稿「【截图占位】」）：
- 图1–4：继续用 report-figures 架构/链路图（替换占位段）
- 图5：场景理解拼贴（关键帧+OCR+要点），不是单帧乱放
- 图6：Web 首页
- 图7：课程详情（视频+场景理解侧栏）
- 图8：问答（紧挨图7之后）
"""
from __future__ import annotations

import shutil
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = Path(r"c:\Users\lenovo\Desktop\大创 zhixue")
SRC = next(p for p in ROOT.glob("*.docx") if p.stat().st_size == 41285)
DST = ROOT / "二稿_视频实测与CMTEI更新.docx"
SCREENS = ROOT / "zhixue-multimodal" / "docs" / "video-realtime" / "screens"
FIGS = ROOT / "zhixue-multimodal" / "docs" / "report-figures"


def set_run_song(run, size=12, bold=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.name = "宋体"
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.get_or_add_rFonts()
    rFonts.set(qn("w:eastAsia"), "宋体")


def replace_text(p, text: str, *, size=12):
    p.text = ""
    run = p.add_run(text)
    set_run_song(run, size=size)
    return p


def put_image(p, image: Path, width_cm: float = 14.0):
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(image), width=Cm(width_cm))
    return p


def insert_before_ref(doc: Document, image: Path, caption: str):
    """在「参考文献」标题前插入图+图注。"""
    ref = None
    for p in doc.paragraphs:
        if p.text.strip().startswith("参考文献"):
            ref = p
            break
    if ref is None:
        return
    parent = ref._element.getparent()
    idx = parent.index(ref._element)

    def make_empty_p():
        return OxmlElement("w:p")

    p_img = make_empty_p()
    p_cap = make_empty_p()
    parent.insert(idx, p_cap)
    parent.insert(idx, p_img)

    # 用临时段落生成 drawing 再挪入
    tmp = doc.add_paragraph()
    tmp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    tmp.add_run().add_picture(str(image), width=Cm(14.0))
    for child in list(tmp._element):
        p_img.append(child)
    tmp._element.getparent().remove(tmp._element)
    pPr = OxmlElement("w:pPr")
    jc = OxmlElement("w:jc")
    jc.set(qn("w:val"), "center")
    pPr.append(jc)
    p_img.insert(0, pPr)

    r = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), "24")
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:eastAsia"), "宋体")
    rPr.append(sz)
    rPr.append(rFonts)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = caption
    r.append(rPr)
    r.append(t)
    p_cap.append(r)


def main():
    if DST.exists() and DST.resolve() != SRC.resolve():
        DST.unlink()
    shutil.copy2(SRC, DST)
    doc = Document(str(DST))
    paras = doc.paragraphs

    # 摘要
    replace_text(
        paras[12],
        "截至本稿修订，Course/Job 已落库 PostgreSQL，上传—任务—转写—时间轴—问答主链路可贯通；"
        "多媒体流水线（含 fixture 降级）与会话鉴权骨架已合入主分支；检索侧落地跨模态时序证据索引"
        "（CMTEI）与自适应证据融合权重（AEFW）。场景侧增加关键帧抽帧、画面 OCR 与抽取式要点整理"
        "（明确区分：这是「场景理解页」，不是解析原始 PPT 文件）。自动化测试 29 项通过。"
        "真实视频样例（sample.mp4 前 90s）完成 ASR+场景理解接入前端演示。人工验收仍为“有条件通过”。",
    )

    # 图1–4：架构类占位 → report-figures（位置对应原【截图占位】段）
    mapping_arch = [
        (42, FIGS / "01-architecture.png", 43, "图1 系统架构总览"),
        (53, FIGS / "02-data-pipeline.png", 54, "图2 数据处理链路（上传→感知→时间轴→问答）"),
        (73, FIGS / "05-alignment-timeline.png", 74, "图3 时间轴对齐示意（字幕片段与 PPT/场景页）"),
        (81, FIGS / "03-rag-flow.png", 82, "图4 课程级检索问答流程（含 CMTEI）"),
    ]
    for img_i, img, cap_i, cap in mapping_arch:
        if img.exists():
            put_image(paras[img_i], img, 14.0)
        replace_text(paras[cap_i], cap)

    # 3.5 / 创新叙述
    replace_text(
        paras[76],
        "问答接口 POST /api/v1/courses/{id}/ask：在 CMTEI 上检索 Top-K 证据（可含场景页摘要/OCR），"
        "按 AEFW 融合词法、时序与跨模态一致性，返回 evidence 链。向量库仍为规划增强：",
    )
    replace_text(
        paras[80],
        "主路径为 CMTEI+AEFW（method=cmtei），保留 baseline 子串供消融。场景理解页提供画面文字与要点，"
        "与字幕时间轴对齐后进入索引；不宣称已自动解析任意课堂 PPT 原文件。",
    )

    # 图5：场景拼贴（原多媒体例图占位 P93）
    collage = SCREENS / "05-scene-collage.png"
    if collage.exists():
        put_image(paras[93], collage, 14.0)
    replace_text(
        paras[94],
        "图5 场景理解例图（关键帧 + 画面 OCR + 字幕要点整理；样例为短视频口播，非课件 PPT 原件）",
    )

    # 图6：首页（P99）
    if (SCREENS / "01-home.png").exists():
        put_image(paras[99], SCREENS / "01-home.png", 13.5)
    replace_text(
        paras[100],
        "图6 Web 首页（健康检查 ok；课程「真实视频·场景理解」）",
    )

    # 图7：课程详情（P101）— 原小程序位，改为课程场景理解页并注明
    if (SCREENS / "02-course-timeline.png").exists():
        put_image(paras[101], SCREENS / "02-course-timeline.png", 13.5)
    replace_text(
        paras[102],
        "图7 Web 课程详情（真实视频播放区 + 字幕时间轴 +「场景理解」侧栏：关键帧/OCR/要点；"
        "小程序截图待合规域名就绪后另补）",
    )

    # 4.3 / 4.4
    replace_text(
        paras[98],
        "本地：docker compose up -d → uvicorn:8000 → npm run dev:5173。"
        "演示：健康检查 → 进入场景理解课程 → 查看关键帧要点 → ask。"
        "实测：90s 样例经 FFmpeg 抽帧、RapidOCR、faster-whisper 与要点整理后写入 timeline。"
        "截图见图5–图8。",
    )
    replace_text(
        paras[104],
        "主链路可跑通。pytest 现 29 passed。真实视频实测产出场景理解页（OCR+要点）与 CMTEI 问答证据；"
        "样例内容为口播短视频，画面文字以字幕条为主，不当作正式课堂 PPT 解析结果宣称。",
    )

    # 5.3 创新点
    replace_text(
        paras[115],
        "底层 ASR/OCR 复用开源组件；创新在 CMTEI/AEFW 与「关键帧画面理解 + 抽取式要点整理」的组织方式。"
        "明确边界：未声称通用 PPT 文件结构还原，而是课程媒体的场景级摘要页。",
    )
    replace_text(
        paras[116],
        "（1）CMTEI 跨模态时序证据索引：节点含 ASR/场景页/融合边，而非扁平台词列表。",
    )
    replace_text(
        paras[117],
        "（2）场景理解管线：定时关键帧 → OCR（滤除平台水印）→ 与时间窗字幕做抽取式要点 → 生成场景页。",
    )
    replace_text(
        paras[118],
        "（3）AEFW 三通道融合检索与 evidence 链；保留 baseline 消融。",
    )
    replace_text(
        paras[119],
        "（4）契约/fixture 双模式与课程隔离工程化交付。",
    )

    replace_text(
        paras[122],
        "待深化：正式 PPT/板书专用解析与版面结构还原仍弱（当前为关键帧场景页）；"
        "pgvector+LLM、噪声评测集、小程序 HTTPS 提审材料未全绿。",
    )
    replace_text(
        paras[124],
        "下一步：增强板书/PPT 页检测与结构化摘要；巩固 CMTEI 评测；pgvector；域名与提审。",
    )

    # 表
    t0 = doc.tables[0]
    t0.rows[7].cells[2].text = "进行中（CMTEI+场景理解已落地；pgvector/彩排规划）"
    t0.rows[8].cells[2].text = "持续（验收有条件通过；pytest 29；真实视频场景理解实测完成）"
    t2 = doc.tables[2]
    t2.rows[2].cells[1].text = "FFmpeg、ASR/OCR、关键帧场景理解、fixture"
    t2.rows[3].cells[1].text = "ask 契约、CMTEI+AEFW、evidence、场景页摘要入索引"
    t2.rows[3].cells[2].text = "pgvector + 正式 LLM；PPT 原件结构解析"

    replace_text(
        paras[143],
        "相对「二稿_加入视频实测前备份」：纠正截图错位；将「台词冒充 PPT」改为关键帧 OCR+要点整理的场景理解页；"
        "更新 CMTEI/测试数字与诚实边界说明。原备份文件未覆盖。",
    )

    # 图8 问答
    ask = SCREENS / "03-course-ask.png"
    if ask.exists():
        insert_before_ref(
            doc,
            ask,
            "图8 Web 问答截图（CMTEI；可引用场景页时间与页号）",
        )

    doc.save(str(DST))
    print("SAVED", DST, DST.stat().st_size)
    print("SRC_UNCHANGED", SRC.name, SRC.stat().st_size)


if __name__ == "__main__":
    main()
