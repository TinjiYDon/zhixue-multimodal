# -*- coding: utf-8 -*-
"""把慕课短片段截图写回「二稿_按老师批注修订.docx」（不改备份原件）。"""
from __future__ import annotations

import shutil
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

ROOT = Path(r"c:\Users\lenovo\Desktop\大创 zhixue")
SRC = ROOT / "二稿_按老师批注修订.docx"
DST = ROOT / "二稿_按老师批注修订.docx"  # 原地更新修订稿
BAK_GUARD = next(p for p in ROOT.glob("*.docx") if p.stat().st_size == 41285)
SCREENS = ROOT / "zhixue-multimodal" / "docs" / "video-realtime" / "screens"
FIGS = ROOT / "zhixue-multimodal" / "docs" / "report-figures"


def set_song(run, size=12):
    run.font.size = Pt(size)
    run.font.name = "宋体"
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.get_or_add_rFonts()
    rFonts.set(qn("w:eastAsia"), "宋体")


def set_text(p, text: str):
    p.text = ""
    r = p.add_run(text)
    set_song(r)


def put_img(p, path: Path, w=13.5):
    if not path.exists():
        return
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run().add_picture(str(path), width=Cm(w))


def main():
    assert BAK_GUARD.exists() and BAK_GUARD.stat().st_size == 41285
    assert SRC.exists()
    # 工作副本，避免写坏时丢图：先拷到临时再替换
    tmp = ROOT / "_tmp_midterm_mooc.docx"
    shutil.copy2(SRC, tmp)
    doc = Document(str(tmp))
    paras = doc.paragraphs

    # 摘要：慕课短片段已实测
    set_text(
        paras[12],
        "截至中期，课程与任务数据已写入 PostgreSQL；上传、任务调度、语音转写、时间轴生成到课程问答的主流程已贯通。"
        "多媒体处理链路（含无图形处理器时的模拟数据降级）与会话鉴权框架已并入主开发分支。"
        "检索方面实现了跨模态时序证据索引（CMTEI）与自适应证据融合权重（AEFW）；"
        "场景方面增加关键帧抽取、画面文字识别与抽取式要点整理，并说明其为「场景理解页」，"
        "并非对原始 PPT 文件的版式解析。自动化测试通过 29 项。"
        "真实视频实测已改用 B 站公开的复旦大学《人工智能导论》课堂讲授片段（约 35 秒），"
        "完成语音转写、场景理解与前端联调演示；人工验收结论为有条件通过。"
        "报告在文献评述基础上给出研究目标、解决路线，并对系统链路与关键算子作形式化说明。",
    )

    collage = SCREENS / "05-scene-collage.png"
    if collage.exists():
        put_img(paras[93], collage, 14.0)
    set_text(
        paras[94],
        "图5 场景理解例图（关键帧、画面文字识别与字幕要点整理）。"
        "实测素材：复旦大学《人工智能导论》公开课短片段（约 35 秒，来源 B 站公开转载），"
        "讲授内容为搜索问题中的格子世界示例；非短视频口播。",
    )

    if (SCREENS / "01-home.png").exists():
        put_img(paras[99], SCREENS / "01-home.png", 13.5)
    set_text(paras[100], "图6 Web 首页（健康检查正常；含慕课课堂实测课程入口）")

    if (SCREENS / "02-course-timeline.png").exists():
        put_img(paras[101], SCREENS / "02-course-timeline.png", 13.5)
    set_text(
        paras[102],
        "图7 Web 课程详情（慕课短片段播放、字幕时间轴与场景理解侧栏："
        "关键帧缩略图、画面文字与要点列表；侧栏不是原始 PPT 文件解析）",
    )

    set_text(
        paras[98],
        "本地复现：容器编排启动后，后端 8000、前端 5173。"
        "演示顺序：健康检查 → 进入慕课实测课程 → 查看场景理解页 → 问答。"
        "本次实测使用约 35 秒课堂讲授短片段（tiny 语音识别模型以加快演示），"
        "截图见图5至图8。",
    )
    set_text(
        paras[104],
        "主流程可贯通，自动化测试通过 29 项。"
        "慕课课堂短片段实测得到 10 段字幕、3 个场景理解页，问答可返回时间与页号证据。"
        "功能深化事项见后续计划，不否定主链路已打通。",
    )

    # 更新图8：找「图8」段落或参考文献前的图片附近——直接替换含「图8」的图注，
    # 并尝试替换其前一段为 ask 截图
    ask = SCREENS / "03-course-ask.png"
    for i, p in enumerate(paras):
        t = p.text.strip()
        if t.startswith("图8"):
            set_text(
                p,
                "图8 Web 问答截图（跨模态时序证据索引；慕课课堂短片段）",
            )
            if i > 0 and ask.exists():
                put_img(paras[i - 1], ask, 13.5)
            break

    for p in paras:
        if "中国大学慕课" in p.text and "后续改用" in p.text:
            set_text(
                p,
                "相对此前修订稿，本版按指导教师意见调整书面语与表注，"
                "并用 B 站公开的复旦《人工智能导论》课堂短片段（约 35 秒）完成实测与截图更新。"
                "「二稿_加入视频实测前备份」原件未改动。",
            )
            break

    t0 = doc.tables[0]
    t0.rows[8].cells[2].text = "持续推进（有条件通过；测试 29 项；慕课课堂短片段实测与截图已更新）"

    doc.save(str(tmp))
    shutil.move(str(tmp), str(DST))
    print("UPDATED", DST.name, DST.stat().st_size)
    print("BACKUP", BAK_GUARD.name, BAK_GUARD.stat().st_size)


if __name__ == "__main__":
    main()
