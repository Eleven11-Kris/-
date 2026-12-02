"""课件接入相关：pptx 解析、脏字符容错、按课件回答的分支。"""

from __future__ import annotations

import io
import zipfile

import pytest

from tutor import chain, knowledge, materials


def _minimal_pptx(*slides: str) -> bytes:
    """拼一个最小的 pptx：只要 ppt/slides/slideN.xml 里有 <a:t> 文字就够。"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i, text in enumerate(slides, 1):
            xml = (
                '<?xml version="1.0"?><p:sld xmlns:p="p" xmlns:a="a"><p:cSld><p:spTree>'
                f"<p:sp><p:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp>"
                "</p:spTree></p:cSld></p:sld>"
            )
            zf.writestr(f"ppt/slides/slide{i}.xml", xml)
    return buf.getvalue()


def test_pptx_text_is_extracted_in_slide_order():
    raw = _minimal_pptx("第一步：估计窗口", "第二步：计算异常收益")
    text = materials._extract_text(raw, ".pptx")
    assert "[幻灯片 1]" in text and "[幻灯片 2]" in text
    assert text.index("估计窗口") < text.index("异常收益"), "幻灯片顺序不能乱"


def test_pptx_is_listed_as_supported():
    assert ".pptx" in materials.SUPPORTED


def test_ingest_survives_surrogate_characters(tmp_path, monkeypatch):
    """PDF 里数学字体常抽出孤立代理字符，不能让它把整份材料废掉。"""
    monkeypatch.setattr(materials, "MATERIAL_DIR", tmp_path)
    raw = "公式 \ud835\udc4b 后面还有正文".encode("utf-8", "surrogatepass")
    info = materials.ingest(raw, "有怪字符.txt")
    assert info["n_chars"] > 0
    assert (tmp_path / f"{info['material_id']}.json").exists()


def test_ingest_failure_leaves_no_half_written_file(tmp_path, monkeypatch):
    """序列化失败不能留下 0 字节文件——那会让列表和检索都读到半成品。"""
    monkeypatch.setattr(materials, "MATERIAL_DIR", tmp_path)

    def boom(*a, **k):
        raise ValueError("模拟抽取失败")

    monkeypatch.setattr(materials, "_extract_text", boom)
    with pytest.raises(ValueError):
        materials.ingest(b"x", "坏文件.txt")
    assert not list(tmp_path.glob("*.json"))


# ---------------------------------------------------------------- 按课件回答

def test_material_branch_answers_from_courseware(monkeypatch):
    """课件里有、知识节点里没有的主题：要按课件答，不能拒答。

    显式把「没有概念命中」造出来，避免以后给该主题补节点后这条测试失效。
    """
    fake = [{"material_id": "m1", "filename": "Chap 6：Fama-MacBeth.pdf", "i": 0,
             "text": "Step2, cross-sectional regression for each time t.", "score": 15.8}]
    monkeypatch.setattr(chain.materials, "search", lambda *a, **k: fake)
    monkeypatch.setattr(chain.knowledge, "match_concepts", lambda *a, **k: [])
    reply = chain.respond("某个课件里讲过但知识库没收的主题")
    assert reply.intent == "material"
    assert reply.citations and reply.citations[0]["filename"].startswith("Chap 6")
    assert "课件" in reply.answer


def test_weak_citation_does_not_hijack_general_question():
    """检索分数很低的段落不能拿来冒充答案。"""
    assert not chain._strong_cites([{"score": 3.0, "filename": "x", "text": "y"}])
    assert chain._strong_cites([{"score": 12.0, "filename": "x", "text": "y"}])


def test_event_study_is_not_treated_as_did():
    """课里事件研究是独立一章，把它当 DID 别名会答错。"""
    hits = [c.key for c, _ in knowledge.match_concepts("事件研究的估计窗口怎么选")]
    assert "event" in hits
    assert "did" not in hits
    assert "事件研究" not in knowledge.get("did").aliases


def test_acronym_boost_prefers_right_chapter(tmp_path, monkeypatch):
    """中文提问里夹 GARCH，应该命中讲 GARCH 的那份，而不是泛泛讲「模型」的那份。"""
    monkeypatch.setattr(materials, "MATERIAL_DIR", tmp_path)
    materials.ingest("ARCH 与 GARCH 用来刻画波动率聚集。".encode(), "波动率章.txt")
    materials.ingest("本节讲模型的基本设定与估计方法。".encode(), "一般章节.txt")
    hits = materials.search("GARCH 模型用来干什么", k=2)
    assert hits and hits[0]["filename"] == "波动率章.txt"
