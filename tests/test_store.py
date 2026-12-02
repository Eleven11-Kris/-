"""学习档案的耐久性：原子写 + 损坏备份。

档案是单文件 JSON，一次写坏就会影响全部记录；这里守住两条：
写入必须是「临时文件 + 原子替换」，解析失败必须先备份原件再继续。
"""

from __future__ import annotations

import json

from learning import store


def _isolate(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(store, "STORE_PATH", tmp_path / "tutor.json")
    monkeypatch.setattr(store, "_CACHE", None)


def test_save_is_atomic_and_leaves_valid_json(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    store.init_db()
    store.log_message("user", "hello", "general")
    data = json.loads(store.STORE_PATH.read_text(encoding="utf-8"))
    assert data["messages"][0]["content"] == "hello"
    assert not (tmp_path / "tutor.json.tmp").exists()


def test_corrupt_store_is_backed_up_not_overwritten(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    store.STORE_PATH.write_text("{broken", encoding="utf-8")
    store.init_db()
    backups = list(tmp_path.glob("tutor.json.corrupt-*"))
    assert backups, "损坏档案必须先留一份原件"
    assert backups[0].read_text(encoding="utf-8") == "{broken"
    assert json.loads(store.STORE_PATH.read_text(encoding="utf-8"))["datasets"] == {}
