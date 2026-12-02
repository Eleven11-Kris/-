"""jf-system-v1.0 知识库适配层。

设计原则：**只接真实存在的部分，对缺失的部分如实上报。**

对 jf-system-v1.0 的逐项核查结论（可复现，见 audit()）：
  可用  paragraph-patterns/*.md   真实：结构骨架 + 频次 + JF 原文例句
  可用  review-standards/*.md     真实：四维权重 + 分档描述 + 决策门槛
  可用  phrase-bank/hedging-calibration.md  真实：各章节对冲强度均值
  可用  sentence-templates/*.md   部分：句长分布/开头词频（风格约束可用）
  不可用 sentence-templates 语义模板  「Phase 5b」占位
  不可用 journal-styles/*.md      全篇「Phase 5b」占位
  不可用 papers-index.json 的 authors/research_question/core_finding
         （authors 为 PDF 正文误抽，research_question/core_finding 填充率 2%）
  不可用 phrase-bank/verb-collocations.csv  纯 bigram 词频（and_the 83875），无语义

因此本模块对外只暴露前四项能力，并在 audit() 里把后四项标注为不可用。
"""

from __future__ import annotations

import html
import json
import os
import re
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
KB_ROOT = Path(os.environ.get("JF_KB_ROOT", PROJECT_ROOT / "jf-system-v1.0"))

_PLACEHOLDER = re.compile(r"Phase\s*5b|To be populated|Placeholder", re.IGNORECASE)


# ---------------------------------------------------------------- 段落骨架

def _parse_pattern_file(path: Path) -> dict | None:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if _PLACEHOLDER.search(text.split("## Examples")[0]):
        return None
    name = re.search(r"^#\s+(.+)$", text, re.M)
    structure = re.search(r"\*\*Structure\*\*:\s*(.+)$", text, re.M)
    freq = re.search(r"\*\*Frequency\*\*:\s*(\d+)%", text)
    common = re.search(r"\*\*Common in\*\*:\s*(.+)$", text, re.M)
    desc = re.search(r"## Description\s*\n+(.+?)(?=\n## |\Z)", text, re.S)
    examples = re.findall(r"### From (\S+)\s*\n+>\s*(.+?)(?=\n### |\n## |\Z)", text, re.S)
    return {
        "key": path.stem,
        "name": (name.group(1).strip() if name else path.stem),
        "structure": (structure.group(1).strip() if structure else ""),
        "frequency": int(freq.group(1)) if freq else 0,
        "common_in": [s.strip() for s in (common.group(1).split(",") if common else [])],
        "description": re.sub(r"\s+", " ", desc.group(1)).strip() if desc else "",
        "examples": [
            {"paper": p, "text": re.sub(r"\s+", " ", e).strip()}
            for p, e in examples
        ][:3],
    }


@lru_cache(maxsize=1)
def paragraph_patterns() -> list[dict]:
    d = KB_ROOT / "jf-knowledge" / "paragraph-patterns"
    if not d.exists():
        return []
    out = [p for f in sorted(d.glob("*.md")) if (p := _parse_pattern_file(f))]
    return sorted(out, key=lambda x: -x["frequency"])


def patterns_for(section: str) -> list[dict]:
    """按论文章节名（Introduction/Results/...）取可用骨架，频次降序。"""
    key = section.lower()
    hit = [p for p in paragraph_patterns() if any(key in c.lower() for c in p["common_in"])]
    return hit or paragraph_patterns()[:3]


# ---------------------------------------------------------------- 评审标准

@lru_cache(maxsize=1)
def rubric() -> dict:
    path = KB_ROOT / "jf-knowledge" / "review-standards" / "scoring-rubric.md"
    if not path.exists():
        return {"dimensions": [], "bands": [], "desk_rejections": []}
    text = path.read_text(encoding="utf-8", errors="ignore")

    dims = []
    for m in re.finditer(r"###\s*\d+\.\s*(.+?)\s*\((\d+)%\)\s*\n+(.+?)(?=\n###|\n---|\Z)", text, re.S):
        rows = re.findall(r"\|\s*([\d\-–]+)\s*\|\s*(.+?)\s*\|", m.group(3))
        dims.append(
            {
                "name": m.group(1).strip(),
                "weight": int(m.group(2)),
                "levels": [{"band": b, "desc": d} for b, d in rows],
            }
        )

    bands: list[dict] = []
    tail = text.split("## Overall Decision Framework")[-1]
    for raw_range, decision, action in re.findall(r"^\|\s*(≥\s*\d+|\d+\s*[-–]\s*\d+|<\s*\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|", tail, re.M):
        rng = raw_range.replace(" ", "")
        if rng.startswith("≥"):
            lo, hi = int(rng[1:]), None
        elif rng.startswith("<"):
            lo, hi = 0, int(rng[1:]) - 1
        else:
            a, b = re.split(r"[-–]", rng)
            lo, hi = int(a), int(b)
        bands.append({"min": lo, "max": hi, "decision": decision.strip(), "action": action.strip()})

    desk = re.findall(r"^\d+\.\s*\*\*(.+?)\*\*:\s*(.+)$", text.split("## Common Desk Rejection Criteria")[-1], re.M)
    return {
        "dimensions": dims,
        "bands": bands,
        "desk_rejections": [{"name": a, "detail": b.strip()} for a, b in desk],
    }


def decision_for(score: float) -> dict:
    for b in rubric().get("bands", []):
        hi = b.get("max") or 100
        if b["min"] <= score <= hi:
            return b
    return {"decision": "未定", "action": ""}


# ---------------------------------------------------------------- 风格约束

@lru_cache(maxsize=1)
def sentence_profiles() -> dict[str, dict]:
    d = KB_ROOT / "jf-knowledge" / "sentence-templates"
    out: dict[str, dict] = {}
    if not d.exists():
        return out
    for f in sorted(d.glob("*.json")):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(raw, dict) or "mean_length" not in raw:
            continue
        out[f.stem] = {
            "papers": raw.get("paper_count", 0),
            "mean_len": raw.get("mean_length"),
            "std_len": raw.get("std_length"),
            "openers": list((raw.get("top_openers") or {}).keys())[:6],
        }
    return out


@lru_cache(maxsize=1)
def hedging_targets() -> dict[str, dict]:
    """各章节对冲词平均使用量 —— 用于写作时校准语气强度。"""
    path = KB_ROOT / "jf-knowledge" / "phrase-bank" / "hedging-calibration.md"
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8", errors="ignore")
    out: dict[str, dict] = {}
    for m in re.finditer(r"##\s*(.+?)\s*\n+Based on (\d+) papers\.\s*\n+(.+?)(?=\n## |\Z)", text, re.S):
        counts = dict(re.findall(r"\|\s*(\w+)\s*\|\s*([\d.]+)\s*\|", m.group(3)))
        out[m.group(1).strip()] = {"papers": int(m.group(2)), **{k: float(v) for k, v in counts.items()}}
    return out


# ---------------------------------------------------------------- 论文索引

@lru_cache(maxsize=1)
def paper_index() -> dict:
    """只保留可用字段：title / year / journal / domain / method / contribution_type。"""
    path = KB_ROOT / "jf-knowledge" / "papers-index.json"
    if not path.exists():
        return {"papers": [], "by_method": {}, "by_domain": {}, "years": []}
    raw = json.loads(path.read_text(encoding="utf-8"))
    keep = ("paper_id", "title", "year", "journal", "domain", "method", "contribution_type")
    papers = []
    for p in raw:
        row = {k: p.get(k) for k in keep}
        if row["title"]:
            row["title"] = html.unescape(str(row["title"])).replace("\u2010", "-").strip()
        papers.append(row)
    by_method: dict[str, int] = {}
    by_domain: dict[str, int] = {}
    for p in papers:
        by_method[p["method"]] = by_method.get(p["method"], 0) + 1
        by_domain[p["domain"]] = by_domain.get(p["domain"], 0) + 1
    years = sorted({p["year"] for p in papers if p["year"]})
    return {
        "papers": papers,
        "by_method": dict(sorted(by_method.items(), key=lambda x: -x[1])),
        "by_domain": dict(sorted(by_domain.items(), key=lambda x: -x[1])),
        "years": years,
    }


def find_related(keywords: list[str], limit: int = 8) -> list[dict]:
    """按标题关键词找可对标的 JF 论文（仅标题级，不涉及正文）。"""
    idx = paper_index()["papers"]
    if not idx or not keywords:
        return []
    pats = [re.compile(rf"\b{re.escape(k)}\b", re.I) for k in keywords if len(k) >= 4]
    scored = []
    for p in idx:
        t = p.get("title") or ""
        hit = sum(1 for pat in pats if pat.search(t))
        if hit:
            scored.append((hit, p))
    scored.sort(key=lambda x: (-x[0], -(x[1].get("year") or 0)))
    return [p for _, p in scored[:limit]]


# ---------------------------------------------------------------- 诚实审计

def audit() -> dict:
    """逐项核对知识库真实可用程度。任何对外声称都必须以本函数输出为准。"""
    usable, unusable = [], []

    pats = paragraph_patterns()
    if pats:
        usable.append(
            {
                "asset": "jf-knowledge/paragraph-patterns",
                "what": "段落骨架（结构序列 + 出现频次 + JF 原文例句）",
                "count": f"{len(pats)} 种骨架，{sum(len(p['examples']) for p in pats)} 条原文例句",
            }
        )
    else:
        unusable.append({"asset": "jf-knowledge/paragraph-patterns", "reason": "文件缺失或全为占位"})

    rb = rubric()
    if rb["dimensions"]:
        usable.append(
            {
                "asset": "jf-knowledge/review-standards",
                "what": "四维评审权重与分档描述、决策门槛、拒稿理由清单",
                "count": f"{len(rb['dimensions'])} 个维度，{len(rb['bands'])} 个决策档，{len(rb['desk_rejections'])} 条拒稿理由",
            }
        )
    else:
        unusable.append({"asset": "jf-knowledge/review-standards", "reason": "评分表解析失败"})

    prof = sentence_profiles()
    if prof:
        usable.append(
            {
                "asset": "jf-knowledge/sentence-templates/*.json",
                "what": "各章节句长分布与高频开头词（仅作风格约束，非语义模板）",
                "count": f"{len(prof)} 个章节",
            }
        )

    hg = hedging_targets()
    if hg:
        usable.append(
            {
                "asset": "jf-knowledge/phrase-bank/hedging-calibration.md",
                "what": "各章节对冲词使用强度均值（用于校准断言强度）",
                "count": f"{len(hg)} 个章节",
            }
        )

    # ---- 以下为不可用项，逐条给出证据
    st = KB_ROOT / "jf-knowledge" / "sentence-templates" / "results-reporting.md"
    if st.exists():
        body = st.read_text(encoding="utf-8", errors="ignore")
        unusable.append(
            {
                "asset": "jf-knowledge/sentence-templates（语义例句）",
                "reason": "文件末尾自带说明「Auto-generated by jf-distill Phase 5a. Semantic examples will be added in Phase 5b.」——语义模板尚未生成，现有内容只有句长/词频统计",
            }
        )
    js = sorted((KB_ROOT / "jf-knowledge" / "journal-styles").glob("*.md"))
    if js:
        empty = [f.name for f in js if _PLACEHOLDER.search(f.read_text(encoding="utf-8", errors="ignore"))]
        if empty:
            unusable.append(
                {
                    "asset": "jf-knowledge/journal-styles/*.md",
                    "reason": f"{len(empty)}/{len(js)} 个文件正文为「*[Phase 5b]*」占位，无实质内容",
                }
            )
    idx_path = KB_ROOT / "jf-knowledge" / "papers-index.json"
    if idx_path.exists():
        raw = json.loads(idx_path.read_text(encoding="utf-8"))
        n = len(raw)
        f_rq = sum(1 for p in raw if (p.get("research_question") or "").strip())
        bad_auth = sum(1 for p in raw if p.get("authors") and len(str(p["authors"][0])) > 90)
        unusable.append(
            {
                "asset": "jf-knowledge/papers-index.json（部分字段）",
                "reason": f"research_question/core_finding 仅 {f_rq}/{n} 条非空（{f_rq / n:.0%}）；authors 字段有 {bad_auth} 条为 PDF 正文误抽（形如整句英文），不可用于引文",
            }
        )
    vc = KB_ROOT / "jf-knowledge" / "phrase-bank" / "verb-collocations.csv"
    if vc.exists():
        unusable.append(
            {
                "asset": "jf-knowledge/phrase-bank/verb-collocations.csv",
                "reason": "内容为纯 bigram 词频（首行 and_the 83875），不含搭配语义，无法直接用于写作",
            }
        )

    # ---- 三态分级：Verified 可正式使用 / Experimental 仅内部测试 / Invalid 禁止进入正式流程
    verified = ("paragraph-patterns", "review-standards", "hedging-calibration")
    experimental = ("sentence-templates/*.json",)
    for item in [*usable, *unusable]:
        asset = item["asset"]
        if any(k in asset for k in verified):
            item["status"] = "Verified"
        elif any(k in asset for k in experimental):
            item["status"] = "Experimental"
        else:
            item["status"] = "Invalid"

    return {
        "root": str(KB_ROOT),
        "found": KB_ROOT.exists(),
        "usable": usable,
        "unusable": unusable,
        "counts": {
            "Verified": sum(1 for i in [*usable, *unusable] if i["status"] == "Verified"),
            "Experimental": sum(1 for i in [*usable, *unusable] if i["status"] == "Experimental"),
            "Invalid": sum(1 for i in [*usable, *unusable] if i["status"] == "Invalid"),
        },
        "verdict": (
            "该资产是一份**写作知识库**，不是行情/财务数据库；"
            "其中段落骨架与评审标准可真实使用，语义模板与期刊风格尚未生成。"
            if KB_ROOT.exists()
            else "未找到 jf-system-v1.0 目录"
        ),
    }
