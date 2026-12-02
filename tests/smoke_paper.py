"""流水线冒烟测试：用示例面板数据跑通全流程，检查产物与审计。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from finmetrics.dataio import load_dataframe, profile_dataframe, resolve_dataset, save_upload
from finmetrics.sampledata import ensure_samples
from paper import jfkb, pipeline
from paper.design import ResearchDesign, VariableSpec, prefill

def main() -> int:
    files = ensure_samples()
    path = files["firm_panel"]
    ds_id, _ = save_upload(path.read_bytes(), path.name)
    df = load_dataframe(resolve_dataset(ds_id))
    prof = profile_dataframe(df, ds_id, path.name)

    d = prefill(df, prof, y="roa", x=["growth", "leverage"], controls=[])
    d.title = "成长性与杠杆率对企业盈利能力的影响：基于面板固定效应的证据"
    d.question = "在控制企业不可观测的个体特征之后，成长性与杠杆率各自与企业盈利能力呈现怎样的关系？"
    d.gap = "已有研究多用截面数据，难以区分个体异质性与变量本身的解释力"
    d.hypothesis = "在控制个体效应后，成长性越高的企业盈利能力越强，杠杆率越高的企业盈利能力越弱"
    d.hypothesis_sign = "-"
    d.identification = "相关性"
    d.identification_note = "固定效应吸收不随时间变化的个体特征，但无法排除时变遗漏变量与反向因果"
    d.sample_desc = "60 家企业 8 年平衡面板"
    d.data_source = "示例面板数据 firm_panel.csv"
    d.mechanism = "成长性通过规模扩张摊薄固定成本，杠杆率通过提高财务困境成本压低盈利"
    d.heterogeneity = ["firm_size"]
    d.variables = [
        VariableSpec(name="roa", role="y", label="盈利能力", measure="资产收益率", source="firm_panel", expect_sign=""),
        VariableSpec(name="growth", role="x", label="成长性", measure="营业收入增长率", source="firm_panel", expect_sign="+"),
        VariableSpec(name="leverage", role="x", label="杠杆率", measure="总负债/总资产", source="firm_panel", expect_sign="-"),
        VariableSpec(name="firm_size", role="heterogeneity", label="企业规模", measure="总资产的自然对数", source="firm_panel", expect_sign=""),
    ]
    d.keywords = ["growth", "leverage", "roa"]

    print("=" * 70)
    print("知识库审计")
    print("=" * 70)
    au = jfkb.audit()
    for u in au["usable"]:
        print(f"  可用  {u['asset']}: {u['count']}")
    for u in au["unusable"]:
        print(f"  不可用 {u['asset']}: {u['reason'][:80]}")
    print()

    print("=" * 70)
    print("运行流水线")
    print("=" * 70)
    m = pipeline.run_pipeline(d, on_stage=lambda s: print(f"  [{s['status']:>6}] {s['title']} — {s['detail'][:100]}"))

    if m.get("error"):
        print("\n[失败]", m["error"])
        return 1

    print()
    print("=" * 70)
    print("完整性审计")
    print("=" * 70)
    rep = m["integrity"]
    print(f"  得分 {rep['score']}  溯源率 {rep['coverage']:.1%}  未溯源 {rep['n_untraced']}  因果越界 {len(rep['causal_flags'])}")
    print(f"  {rep['verdict']}")
    for u in rep["untraced"]:
        print(f"    ! {u['token']}  ← {u['context'][:70]}")
    for c in rep["causal_flags"]:
        print(f"    ! {c['verb']}  ← {c['sentence'][:70]}")

    print()
    print("运行次数:", m["n_runs"], "| 文件:", m["files"]["dir"])
    print()
    print("=" * 70)
    print("正文前 90 行")
    print("=" * 70)
    for line in m["markdown"].split("\n")[:90]:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
