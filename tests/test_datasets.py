"""数据集列表的生命周期：来源、最近使用、重命名、归档。

评审反馈：数据集一多就找不到。根因不是条数，而是三件事——
同名文件分不清、合并产物只增不减、列表没有排序依据。
"""

from __future__ import annotations

import pandas as pd

from finmetrics.dataio import profile_dataframe
from learning import store


def _save(name: str, rows: int = 6, kind: str = "upload") -> str:
    df = pd.DataFrame({"firm_id": [f"F{i}" for i in range(rows)], "roa": [float(i) for i in range(rows)]})
    prof = profile_dataframe(df, f"{name}-{rows}", name)
    store.save_dataset(prof, kind=kind)
    return prof.dataset_id


def test_profile_warns_about_numeric_text_columns():
    """上传时就要提示「看起来是数值、其实带符号」，别等预检查才拦。"""
    df = pd.DataFrame(
        {
            "roa": ["12.3%", "—", "8.1%", "7.2%"],
            "size": ["1,234.5", "2,000.0", "1,800.2", "1,600.9"],
            "ind": ["A", "B", "A", "C"],
        }
    )
    prof = profile_dataframe(df, "dirty-1", "dirty.csv")
    hits = [w for w in prof.warnings if "清洗" in w]
    assert hits, prof.warnings
    assert "roa" in hits[0] and "size" in hits[0]
    assert "ind" not in hits[0], "真正的分类列不能被误报"


def test_list_reports_kind_and_columns():
    """列表要能区分「我上传的」和「合并生成的」，并且带列名供搜索。"""
    did = _save("life_upload.csv")
    row = next(r for r in store.list_datasets() if r["dataset_id"] == did)
    assert row["kind"] == "upload"
    assert row["display_name"] == "life_upload.csv"
    assert "firm_id" in row["columns"] and "roa" in row["columns"]


def test_derived_dataset_is_marked():
    did = _save("merged_life.csv", kind="derived")
    assert next(r for r in store.list_datasets() if r["dataset_id"] == did)["kind"] == "derived"


def test_touch_moves_dataset_to_top():
    """按最近使用排序：刚打开过的那份要在最上面。"""
    a = _save("life_a.csv")
    b = _save("life_b.csv")
    store.touch_dataset(a)
    assert store.list_datasets()[0]["dataset_id"] == a
    store.touch_dataset(b)
    assert store.list_datasets()[0]["dataset_id"] == b


def test_rename_changes_display_name_only():
    did = _save("life_old.csv")
    store.patch_dataset(did, display_name="主面板 2016-2023")
    row = next(r for r in store.list_datasets() if r["dataset_id"] == did)
    assert row["display_name"] == "主面板 2016-2023"
    assert row["filename"] == "life_old.csv", "文件名不能动，否则数据文件对不上"


def test_archive_hides_but_keeps_record():
    """归档是软删除：列表里看不到，回收站里还在，能恢复。"""
    did = _save("life_trash.csv")
    store.patch_dataset(did, archived=True)
    assert all(r["dataset_id"] != did for r in store.list_datasets())
    assert any(r["dataset_id"] == did for r in store.list_datasets(include_archived=True))

    store.patch_dataset(did, archived=False)
    assert any(r["dataset_id"] == did for r in store.list_datasets())


def test_resaving_same_dataset_keeps_identity():
    """重复上传同一份文件不该变成「新的一条」。"""
    df = pd.DataFrame({"firm_id": ["F1", "F2"], "roa": [1.0, 2.0]})
    prof = profile_dataframe(df, "life_dup", "dup.csv")
    store.save_dataset(prof)
    store.patch_dataset("life_dup", display_name="我改过的名字")
    store.save_dataset(profile_dataframe(df, "life_dup", "dup.csv"))
    row = next(r for r in store.list_datasets() if r["dataset_id"] == "life_dup")
    assert row["display_name"] == "我改过的名字"


def test_patch_unknown_dataset_returns_none():
    assert store.patch_dataset("no-such-id", display_name="x") is None
