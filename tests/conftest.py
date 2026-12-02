"""测试隔离：所有测试写学习档案时都不碰真实 data/tutor.json。"""

from __future__ import annotations

import os
import tempfile

# 必须在 learning.store / finmetrics 被导入之前设置
_TMP = tempfile.mkdtemp(prefix="fin-store-")
os.environ.setdefault("FIN_STORE_PATH", os.path.join(_TMP, "tutor.json"))
# 运行记录与上传副本也必须隔离：否则跑一次测试会在 data/runs、data/uploads 留下几百个目录
os.environ.setdefault("FIN_RUNS_DIR", os.path.join(_TMP, "runs"))
os.environ.setdefault("FIN_UPLOAD_DIR", os.path.join(_TMP, "uploads"))
os.environ.setdefault("FIN_LINEAGE_DIR", os.path.join(_TMP, "lineage"))

# 测试不调用真实模型：置空 key，让教学链走离线模板分支
os.environ["FIN_LLM_API_KEY"] = ""
