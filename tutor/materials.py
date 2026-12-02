"""课程材料库：把学生自己的课件变成可检索的接地材料。

这是 RAG 在产品里唯一站得住脚的用法 ——
不是自建通用百科（大模型已经有了），而是绑定任课老师的讲法，
避免出现「Agent 说的和老师讲的不一样」。
"""

from __future__ import annotations

import json
import math
import re
import zipfile
from collections import Counter
from pathlib import Path

MATERIAL_DIR = Path(__file__).resolve().parent.parent / "data" / "materials"
SUPPORTED = {".txt", ".md", ".csv", ".docx", ".pdf", ".pptx"}
CHUNK_SIZE = 480


def _extract_docx(raw: bytes) -> str:
    try:
        with zipfile.ZipFile(__import__("io").BytesIO(raw)) as zf:
            xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
    except Exception as exc:
        raise ValueError(f"docx 解析失败：{exc}") from exc
    xml = re.sub(r"</w:p>", "\n", xml)
    text = re.sub(r"<[^>]+>", "", xml)
    return re.sub(r"\n{3,}", "\n\n", text)


def _extract_pdf(raw: bytes) -> str:
    try:
        from pypdf import PdfReader  # type: ignore
    except Exception:
        try:
            from PyPDF2 import PdfReader  # type: ignore
        except Exception as exc:
            raise ValueError("读取 PDF 需要安装 pypdf：pip install pypdf") from exc
    import io

    reader = PdfReader(io.BytesIO(raw))
    return "\n\n".join((page.extract_text() or "") for page in reader.pages)


def _extract_pptx(raw: bytes) -> str:
    """pptx 就是一包 XML，按幻灯片顺序取 <a:t> 里的文字。

    课件大多是 PPT，而 python-pptx 是额外依赖；这里用 zipfile 直接读，
    和 docx 的处理方式保持一致，不为了取文字多装一个库。
    """
    import io

    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            slides = sorted(
                (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)),
            )
            if not slides:
                raise ValueError("找不到幻灯片内容")
            parts = []
            for idx, name in enumerate(slides, 1):
                xml = zf.read(name).decode("utf-8", errors="ignore")
                texts = re.findall(r"<a:t>(.*?)</a:t>", xml, flags=re.S)
                body = "\n".join(re.sub(r"<[^>]+>", "", t).strip() for t in texts if t.strip())
                if body:
                    parts.append(f"[幻灯片 {idx}]\n{body}")
    except zipfile.BadZipFile as exc:
        raise ValueError(f"pptx 解析失败：{exc}") from exc
    return "\n\n".join(parts)


def _extract_text(raw: bytes, suffix: str) -> str:
    suffix = suffix.lower()
    if suffix == ".docx":
        return _extract_docx(raw)
    if suffix == ".pptx":
        return _extract_pptx(raw)
    if suffix == ".pdf":
        return _extract_pdf(raw)
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="ignore")


def _chunk(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text)
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n", text) if p.strip()]
    chunks: list[str] = []
    buf = ""
    for p in paras:
        if len(buf) + len(p) + 1 <= CHUNK_SIZE:
            buf = f"{buf}\n{p}".strip()
        else:
            if buf:
                chunks.append(buf)
            while len(p) > CHUNK_SIZE:
                chunks.append(p[:CHUNK_SIZE])
                p = p[CHUNK_SIZE:]
            buf = p
    if buf:
        chunks.append(buf)
    return chunks


def ingest(raw: bytes, filename: str) -> dict:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(f"不支持的材料格式 {suffix}，支持：{', '.join(sorted(SUPPORTED))}")
    text = _extract_text(raw, suffix)
    # PDF 里的数学符号常被抽成孤立代理字符（\ud835 之类），
    # 直接写 utf-8 会抛 UnicodeEncodeError，所以先丢掉无法编码的字符。
    text = text.encode("utf-8", "ignore").decode("utf-8")
    chunks = _chunk(text)
    if not chunks:
        raise ValueError("没有从文件里提取到文本（可能是扫描版 PDF，需要 OCR）")
    material_id = re.sub(r"[^A-Za-z0-9\u4e00-\u9fa5_-]", "_", Path(filename).stem)[:40] + f"_{len(text):x}"
    MATERIAL_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "material_id": material_id,
        "filename": filename,
        "n_chars": len(text),
        "chunks": [{"i": i, "text": c} for i, c in enumerate(chunks)],
    }
    # 先序列化再落盘：序列化失败时不会留下 0 字节的残文件，
    # 否则列表和检索都得为这个半成品做特殊处理。
    body = json.dumps(payload, ensure_ascii=False, indent=2)
    (MATERIAL_DIR / f"{material_id}.json").write_text(body, encoding="utf-8")
    return {"material_id": material_id, "filename": filename, "n_chars": len(text), "n_chunks": len(chunks)}


def list_materials() -> list[dict]:
    MATERIAL_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for p in sorted(MATERIAL_DIR.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            out.append(
                {
                    "material_id": d["material_id"],
                    "filename": d["filename"],
                    "n_chars": d["n_chars"],
                    "n_chunks": len(d.get("chunks", [])),
                }
            )
        except Exception:
            continue
    return out


def _tokenize(text: str) -> list[str]:
    text = text.lower()
    tokens: list[str] = re.findall(r"[a-z]{2,}|\d+", text)
    cjk = re.sub(r"[^\u4e00-\u9fa5]", "", text)
    tokens.extend(cjk[i : i + 2] for i in range(len(cjk) - 1))
    return tokens


def search(query: str, k: int = 3) -> list[dict]:
    """BM25（字符二元组）检索。语料很小，每次现算索引即可。"""
    docs: list[tuple[dict, str, Counter]] = []
    for p in sorted(MATERIAL_DIR.glob("*.json")) if MATERIAL_DIR.exists() else []:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        for c in d.get("chunks", []):
            toks = _tokenize(c["text"])
            if toks:
                docs.append(({"material_id": d["material_id"], "filename": d["filename"], "i": c["i"]}, c["text"], Counter(toks)))
    if not docs:
        return []

    n_docs = len(docs)
    df: Counter = Counter()
    for _, _, tf in docs:
        df.update(tf.keys())
    avg_len = sum(sum(tf.values()) for _, _, tf in docs) / n_docs

    q_tokens = [t for t in _tokenize(query) if t]
    if not q_tokens:
        return []

    k1, b = 1.4, 0.75
    # 大写缩写是强信号：中文提问里夹一个 GARCH / GMM / PSM，
    # 命中它的段落通常就是正确那一章，不该被「模型」「方法」这类高频字淹没。
    acronyms = [a.lower() for a in re.findall(r"\b[A-Z]{2,8}\b", query)]
    scored = []
    for meta, text, tf in docs:
        dl = sum(tf.values())
        score = 0.0
        for t in q_tokens:
            if t not in tf:
                continue
            idf = math.log(1 + (n_docs - df[t] + 0.5) / (df[t] + 0.5))
            score += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * dl / avg_len))
        if score > 0 and any(a in tf for a in acronyms):
            score *= 1.8
        if score > 0:
            scored.append((score, meta, text))
    scored.sort(key=lambda x: -x[0])
    return [
        {**meta, "text": text, "score": round(score, 3)}
        for score, meta, text in scored[:k]
    ]
