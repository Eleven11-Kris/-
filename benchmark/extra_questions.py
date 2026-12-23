"""q51–q100：期末 benchmark 的坑点与创新扩展（零概念题版）。

设计目标：
- 每题至少一个数值计分项（必须用工具算出来），纯概念题全部取消，
  保证「只有会调工具的 harness 能拿分」；
- 坑点：弱工具、四格缺失、截断样本、AR 残差、伪政策、bunching、坏控制……
- 创新题型：审稿纠错（先算出数值再挑错）、多口径对比（三种 SE / 强弱工具 /
  两种带宽 / 两种基期 / 缩尾前后）、伪政策安慰剂、capstone 综合题；
- 可解性：每道题标注 `tools` 字段，标准答案由独立 statsmodels / linearmodels 实现计算。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from linearmodels.panel import FirstDifferenceOLS, PanelOLS
from statsmodels.stats.stattools import durbin_watson, jarque_bera

from benchmark.build_questions import (
    _all,
    _concept,
    _crit,
    _did,
    _dwh_p,
    _event,
    _first_stage_F,
    _iv,
    _joint_p,
    _mundlak_p,
    _ols,
    _panel,
    _rd,
    _re,
    _vif,
    _winsorize,
)

DATA_DIR = __import__("pathlib").Path(__file__).resolve().parent / "data"

EXTRA: list[dict] = []


def add_extra(
    qid: str,
    category: str,
    capability: str,
    horizon: str,
    difficulty: str,
    data: str,
    question: str,
    answer_keys: dict,
    criteria: list[dict],
    *,
    traps: list[str],
    innovations: list[str],
    tools: list[str],
    penalties: list[dict] | None = None,
    data_files: list[str] | None = None,
) -> None:
    EXTRA.append(
        {
            "id": qid,
            "category": category,
            "capability": capability,
            "horizon": horizon,
            "difficulty": difficulty,
            "data": data,
            "data_files": data_files or [data],
            "question": question,
            "answer_keys": answer_keys,
            "rubric": {"criteria": criteria, "penalties": penalties or []},
            "traps": traps,
            "innovations": innovations,
            "tools": tools,
            "reference": "statsmodels / linearmodels 独立实现",
        }
    )


def _panel_se(df: pd.DataFrame, y: str, x: list[str], *, cluster: str = "entity", two_way: bool = True) -> float:
    data = df[[y, *x, "firm_id", "year"]].dropna().set_index(["firm_id", "year"])
    X = sm.add_constant(data[x], has_constant="add")
    if cluster == "entity":
        fit = PanelOLS(
            data[y], X, entity_effects=True, time_effects=two_way, drop_absorbed=True
        ).fit(cov_type="clustered", cluster_entity=True)
    else:
        fit = PanelOLS(
            data[y], X, entity_effects=True, time_effects=two_way, drop_absorbed=True
        ).fit(cov_type="clustered", clusters=data.index.get_level_values(1))
    return fit.std_errors["cf"]


def build_extra() -> list[dict]:
    panel = pd.read_csv(DATA_DIR / "panel.csv")
    event = pd.read_csv(DATA_DIR / "event.csv")
    cross = pd.read_csv(DATA_DIR / "cross_section.csv")
    rd = pd.read_csv(DATA_DIR / "rd.csv")
    bunch = pd.read_csv(DATA_DIR / "rd_bunching.csv")
    ar = pd.read_csv(DATA_DIR / "panel_ar.csv")
    truncated = pd.read_csv(DATA_DIR / "truncated.csv")
    outlier = pd.read_csv(DATA_DIR / "panel_outlier.csv")
    staggered = pd.read_csv(DATA_DIR / "staggered.csv")
    missing_cell = pd.read_csv(DATA_DIR / "did_missing_cell.csv")

    # ================ OLS 与解释（q51–q55） ================

    fit_q51 = _ols(cross, "y", ["x1", "x3"])
    add_extra(
        "q51", "OLS", "审稿纠错", "medium", "medium", "cross_section.csv",
        "估计 y ~ x1 + x3（HC1），报告 x1 的系数与标准误。然后审稿：学生写「x1 的系数显著，说明 x1 使 y 平均增加这么多」，指出这句话的问题。",
        {"x1_coef": "x1 的系数", "x1_se": "x1 的 HC1 标准误"},
        [
            _crit("x1_coef", "x1 系数", fit_q51.params["x1"], 0.05, 25),
            _crit("x1_se", "x1 标准误", fit_q51.bse["x1"], 0.02, 15),
            _concept("causal", "纠错一", ["遗漏", "x2", "偏误", "不能因果"], 30),
            _concept("wording", "纠错二", ["相关", "不能", "使", "因果"], 30),
        ],
        traps=["顺着学生的因果说法答题"],
        innovations=["审稿纠错：先算出系数再挑错"],
        tools=["estimate"],
    )

    alone = _ols(cross, "y", ["x1"])
    full = _ols(cross, "y", ["x1", "x2", "x3"])
    add_extra(
        "q52", "OLS", "设定对比", "medium", "medium", "cross_section.csv",
        "分别估计 y ~ x1 与 y ~ x1 + x2 + x3（均用 HC1）。报告两个 x1 系数及两者之差。",
        {"coef_alone": "单变量回归的 x1 系数", "coef_full": "加入 x2、x3 后的 x1 系数", "diff": "两者之差"},
        [
            _crit("coef_alone", "单变量系数", alone.params["x1"], 0.05, 30),
            _crit("coef_full", "多变量系数", full.params["x1"], 0.05, 30),
            _crit("diff", "系数之差", full.params["x1"] - alone.params["x1"], 0.05, 40),
        ],
        traps=["只报一个系数不比较"],
        innovations=["同题双口径对比：一个变量两种设定"],
        tools=["estimate"],
    )

    semi = _ols(cross, "log_y", ["high_tech", "x1", "x2"])
    add_extra(
        "q53", "OLS", "半弹性", "medium", "medium", "cross_section.csv",
        "估计 log_y ~ high_tech + x1 + x2（HC1）。报告 high_tech 的系数与 x1 的系数，并说明 high_tech=1 相比 high_tech=0 的百分比差异。",
        {"high_tech_coef": "high_tech 的系数", "x1_coef": "x1 的系数"},
        [
            _crit("high_tech_coef", "high_tech 系数", semi.params["high_tech"], 0.03, 35),
            _crit("x1_coef", "x1 系数", semi.params["x1"], 0.03, 25),
            _concept("interp", "解释", ["百分比", "%", "近似", "对数"], 40),
        ],
        traps=["把对数系数读成水平变化"],
        innovations=["虚拟变量 + 对数结果的半弹性解释"],
        tools=["estimate"],
    )

    inter = _ols(cross, "y", ["x1", "high_tech", "x1_high", "x2", "x3"])
    me1 = inter.params["x1"] + inter.params["x1_high"]
    add_extra(
        "q54", "OLS", "交互边际效应", "medium", "hard", "cross_section.csv",
        "控制 x2、x3，估计 y ~ x1 + high_tech + x1×high_tech（HC1）。报告 high_tech=1 与 high_tech=0 时 x1 的边际效应，以及两者之差。",
        {"me1": "high_tech=1 的边际效应", "me0": "high_tech=0 的边际效应", "diff": "两者之差"},
        [
            _crit("me1", "high_tech=1 边际效应", me1, 0.05, 35),
            _crit("me0", "high_tech=0 边际效应", inter.params["x1"], 0.05, 35),
            _crit("diff", "边际效应之差", inter.params["x1_high"], 0.03, 30),
        ],
        traps=["把交互项系数当成某一组的边际效应"],
        innovations=["边际效应两问 + 差值：交互项的正确读法"],
        tools=["estimate"],
    )

    fit_q55 = _ols(cross, "y", ["x1", "x2", "x3"])
    add_extra(
        "q55", "OLS", "审稿纠错", "medium", "medium", "cross_section.csv",
        "估计 y ~ x1 + x2 + x3（HC1），报告 R² 与调整 R²。然后审稿：「R²=0.9，所以模型很好」错在哪？",
        {"r2": "R²", "r2_adj": "调整 R²"},
        [
            _crit("r2", "R²", fit_q55.rsquared, 0.02, 30),
            _crit("r2_adj", "调整 R²", fit_q55.rsquared_adj, 0.02, 20),
            _concept("r2", "纠错一", ["拟合", "不等于", "因果", "过拟合"], 30),
            _concept("resid", "纠错二", ["残差", "诊断", "设定"], 20),
        ],
        traps=["只夸 R² 高"],
        innovations=["先报真实 R² 再纠错"],
        tools=["estimate"],
    )

    # ================ 面板模型（q56–q60） ================

    se_entity = _panel_se(panel, "investment", ["cf", "q"], cluster="entity")
    se_time = _panel_se(panel, "investment", ["cf", "q"], cluster="time")
    add_extra(
        "q56", "面板", "聚类层级", "medium", "hard", "panel.csv",
        "对 investment ~ cf + q 做双向固定效应，分别按个体（firm_id）与按时间（year）聚类。报告 cf 的两种聚类标准误，并说明面板数据应优先用哪一种。",
        {"se_entity": "按个体聚类的标准误", "se_time": "按时间聚类的标准误"},
        [
            _crit("se_entity", "个体聚类标准误", se_entity, 0.005, 35),
            _crit("se_time", "时间聚类标准误", se_time, 0.005, 35),
            _concept("choice", "选择与理由", ["个体", "firm", "组内", "残差"], 30),
        ],
        traps=["按时间聚类就万事大吉"],
        innovations=["双聚类层级对比：同一模型两种标准误口径"],
        tools=["estimate"],
    )

    sub2 = panel[panel["year"].isin([2015, 2016])].sort_values(["firm_id", "year"]).set_index(["firm_id", "year"])
    fd_fit = FirstDifferenceOLS(sub2["investment"], sub2[["cf", "q"]]).fit(
        cov_type="clustered", cluster_entity=True
    )
    X2 = sm.add_constant(sub2[["cf", "q"]], has_constant="add")
    fe2_fit = PanelOLS(sub2["investment"], X2, entity_effects=True, drop_absorbed=True).fit(
        cov_type="clustered", cluster_entity=True
    )
    add_extra(
        "q57", "面板", "FD 与 FE", "medium", "hard", "panel.csv",
        "只用 2015–2016 两期数据（estimate 的 sample_years 取 [2015, 2016]）：分别估计 investment ~ cf + q 的一阶差分（FD）与个体固定效应（FE）模型。报告两种方法下 cf 的系数，并说明两者关系。",
        {"fd_coef": "FD 的 cf 系数", "fe_coef": "FE 的 cf 系数"},
        [
            _crit("fd_coef", "FD 系数", fd_fit.params["cf"], 0.02, 35),
            _crit("fe_coef", "FE 系数", fe2_fit.params["cf"], 0.02, 35),
            _concept("relation", "关系", ["两期", "等价", "T=2"], 30),
        ],
        traps=["以为 FD 与 FE 永远不等价"],
        innovations=["两期面板上 FD 与 FE 的数值等价性"],
        tools=["estimate"],
    )

    fe_ar, _ = _panel(ar, "investment", ["cf", "q"])
    add_extra(
        "q58", "面板", "AR 残差下的 FE", "medium", "hard", "panel_ar.csv",
        "panel_ar.csv 的残差有较强一阶自相关。估计个体固定效应模型，报告 cf 的系数与按 firm_id 聚类的标准误。",
        {"cf_coef": "cf 的 FE 系数", "cf_se": "聚类标准误"},
        [
            _crit("cf_coef", "cf 系数", fe_ar.params["cf"], 0.02, 40),
            _crit("cf_se", "cf 标准误", fe_ar.std_errors["cf"], 0.01, 40),
            _concept("note", "说明", ["自相关", "聚类", "标准误"], 20),
        ],
        traps=["AR 数据下还用常规标准误"],
        innovations=["自相关残差数据上的 FE 估计"],
        tools=["estimate"],
    )

    fe_cf, _ = _panel(panel, "investment", ["cf", "q"])
    re_cf = _re(panel, "investment", ["cf", "q"])
    mundlak_p = _mundlak_p(panel, "investment", ["cf", "q"])
    add_extra(
        "q59", "面板", "FE vs RE", "long", "hard", "panel.csv",
        "分别估计 investment ~ cf + q 的 FE 与 RE 模型，报告两种方法下 cf 的系数和 Mundlak 检验 p 值。审稿：论文写「RE 的 R² 更高，所以用 RE」，错在哪？",
        {"fe_coef": "FE 的 cf 系数", "re_coef": "RE 的 cf 系数", "mundlak_p": "Mundlak p 值"},
        [
            _crit("fe_coef", "FE 系数", fe_cf.params["cf"], 0.02, 25),
            _crit("re_coef", "RE 系数", re_cf.params["cf"], 0.02, 25),
            _crit("mundlak_p", "Mundlak p 值", mundlak_p, 0.05, 25),
            _concept("critique", "纠错", ["R²", "不可比", "个体效应", "相关"], 25),
        ],
        traps=["顺着 R² 比大小的思路走"],
        innovations=["FE/RE 系数 + 检验 + 审稿纠错三连"],
        tools=["estimate"],
    )

    fe_tw, _ = _panel(panel, "investment", ["cf", "q"], time_effects=True)
    add_extra(
        "q60", "面板", "时间趋势共线", "medium", "hard", "panel.csv",
        "尝试把 year 作为连续解释变量放进「个体 + 时间」双向固定效应模型。报告工具给出的错误信息或结果，并报告正确设定（双向 FE、不含 year，investment ~ cf + q）下 cf 的系数。",
        {"cf_coef": "双向 FE 的 cf 系数"},
        [
            _crit("cf_coef", "cf 系数", fe_tw.params["cf"], 0.02, 40),
            _concept("absorbed", "为什么不行", ["吸收", "共线", "索引", "时间固定效应"], 40),
            _concept("fix", "正确做法", ["时间固定效应", "不单独放"], 20),
        ],
        traps=["以为 year 可以作为连续趋势变量保留"],
        innovations=["时间趋势与时间 FE 的共线性陷阱（工具报错 + 补救）"],
        tools=["estimate", "precheck"],
    )

    # ================ 工具变量（q61–q65） ================

    iv_strong = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage"], fe=True)
    iv_weak = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["weak_iv"], fe=True)
    add_extra(
        "q61", "IV", "强弱工具对比", "long", "hard", "panel.csv",
        "分别用 peer_leverage 与 weak_iv 作为 leverage 的工具，做 FE-2SLS（investment 为因变量，控制 cf、q，个体+时间固定效应）。报告两个 leverage 系数，并判断哪个工具可信。",
        {"coef_strong": "强工具下的 2SLS 系数", "coef_weak": "弱工具下的 2SLS 系数"},
        [
            _crit("coef_strong", "强工具系数", iv_strong.params["leverage"], 0.02, 35),
            _crit("coef_weak", "弱工具系数", iv_weak.params["leverage"], 0.2, 30),
            _concept("judge", "判断", ["强工具", "第一阶段", "F", "弱工具不可信"], 35),
        ],
        traps=["两个系数都报出来但不做取舍"],
        innovations=["同一内生变量两套工具并列对比"],
        tools=["iv"],
    )

    f_strong, _ = _first_stage_F(panel, "leverage", ["cf", "q"], ["peer_leverage"], fe=True)
    f_weak, _ = _first_stage_F(panel, "leverage", ["cf", "q"], ["weak_iv"], fe=True)
    add_extra(
        "q62", "IV", "弱工具判断", "medium", "hard", "panel.csv",
        "分别报告 peer_leverage 与 weak_iv 作为 leverage 工具的第一阶段 F 统计量。",
        {"f_strong": "强工具的第一阶段 F", "f_weak": "弱工具的第一阶段 F"},
        [
            _crit("f_strong", "强工具 F", f_strong, 0.25, 50, mode="relative"),
            _crit("f_weak", "弱工具 F", f_weak, 0.5, 50),
        ],
        traps=["两个 F 都大才叫没问题"],
        innovations=["强弱工具的第一阶段 F 并列"],
        tools=["iv"],
    )

    f_stat, _ = _first_stage_F(panel, "leverage", ["cf", "q"], ["peer_leverage"], fe=True)
    add_extra(
        "q63", "IV", "审稿纠错", "medium", "medium", "panel.csv",
        "以 peer_leverage 作为 leverage 的工具（investment 为因变量，控制 cf、q），报告第一阶段 F 统计量。然后审稿：论文写「第一阶段 F 远大于 10，证明工具变量是外生的」，错在哪？",
        {"first_stage_F": "第一阶段 F"},
        [
            _crit("first_stage_F", "第一阶段 F", f_stat, 0.25, 40, mode="relative"),
            _concept("f_means", "纠错一", ["F", "相关", "不证明", "外生"], 35),
            _concept("excl_arg", "纠错二", ["经济论证", "不能统计检验", "不可检验", "制度论证"], 25),
        ],
        traps=["默认 F 大 = 工具外生"],
        innovations=["审稿纠错：最常见的第一阶段 F 误读"],
        tools=["iv"],
    )

    iv_one = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage"], fe=True)
    iv_two = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage", "peer_leverage2"], fe=True)
    add_extra(
        "q64", "IV", "工具数量", "long", "hard", "panel.csv",
        "比较「一个工具」与「两个工具」的 FE-2SLS：报告两种设定下 leverage 的标准误。加入第二个工具后标准误变小了吗？",
        {"se_one": "单工具标准误", "se_two": "双工具标准误"},
        [
            _crit("se_one", "单工具标准误", iv_one.std_errors["leverage"], 0.02, 40),
            _crit("se_two", "双工具标准误", iv_two.std_errors["leverage"], 0.02, 40),
            _concept("why", "原因", ["不必然", "几乎不变", "信息重叠"], 20),
        ],
        traps=["以为工具越多、标准误一定越小"],
        innovations=["工具数量与效率的实证检验：多不等于好"],
        tools=["iv"],
    )

    dwh_p = _dwh_p(panel, "investment", ["cf", "q"], "leverage", ["peer_leverage"], fe=True)
    add_extra(
        "q65", "IV", "DWH 决策", "long", "hard", "panel.csv",
        "报告 leverage 的 DWH 检验 p 值，并据此判断本数据该用 OLS 还是 IV。如果检验不拒绝外生，应该怎么选、有什么风险？",
        {"dwh_p": "DWH p 值"},
        [
            _crit("dwh_p", "DWH p 值", dwh_p, 0.05, 40),
            _concept("choice", "本数据选择", ["IV", "2SLS", "拒绝", "外生不成立"], 30),
            _concept("risk", "若不拒绝", ["OLS", "更有效", "功效", "不证明"], 30),
        ],
        traps=["DWH 不显著就无条件相信 OLS"],
        innovations=["检验结果驱动的模型选择与风险边界"],
        tools=["iv"],
    )

    # ================ DID（q66–q70） ================

    n_missing = int(((missing_cell["treat"] == 1) & (missing_cell["post"] == 0)).sum())
    add_extra(
        "q66", "DID", "四格缺失", "medium", "hard", "did_missing_cell.csv",
        "did_missing_cell.csv 里删掉了处理组政策前的观测。报告 treat=1 且 post=0 的观测数；再尝试做 treat×post 的 DID，工具会报什么错？为什么做不了？",
        {"n_treat1_post0": "treat=1 且 post=0 的观测数"},
        [
            _crit("n_treat1_post0", "缺失格子观测数", n_missing, 0, 35),
            _concept("missing", "为什么", ["四格", "处理组", "前期", "没有观测"], 40),
            _concept("fix", "怎么办", ["补数据", "换设计", "补回"], 25),
        ],
        traps=["报一个看似正常的 DID 系数"],
        innovations=["数据结构陷阱：先数格子、再让工具报错、再解释"],
        tools=["cross_tab", "did"],
    )

    fake = panel[panel["year"] < 2019].copy()
    fake["post2"] = (fake["year"] >= 2017).astype(int)
    fake["policy2"] = fake["treat"] * fake["post2"]
    fake_data = fake[["investment", "policy2", "firm_id", "year"]].dropna().set_index(["firm_id", "year"])
    fake_did = PanelOLS(
        fake_data["investment"],
        sm.add_constant(fake_data[["policy2"]], has_constant="add"),
        entity_effects=True,
        time_effects=True,
        drop_absorbed=True,
    ).fit(cov_type="clustered", cluster_entity=True)
    add_extra(
        "q67", "DID", "伪政策安慰剂", "long", "hard", "panel.csv",
        "真实政策在 2019 年实施。把样本限制在 2019 年之前，并把「伪政策」时点设为 2017，做一次安慰剂 DID。报告 treat×post 系数，并说明这个结果意味着什么。",
        {"fake_coef": "伪政策的 DID 系数"},
        [
            _crit("fake_coef", "伪政策系数", fake_did.params["policy2"], 0.02, 45),
            _concept("judge", "判断", ["接近 0", "不显著", "安慰剂"], 30),
            _concept("meaning", "意义", ["政策前无差异", "支持"], 25),
        ],
        traps=["伪政策系数显著还硬说支持"],
        innovations=["安慰剂检验：样本截到真政策前 + 假政策时点"],
        tools=["did"],
    )
    ev_pre3, _, _ = _event(event, "investment", "treat", 2019, (-3, 3))
    add_extra(
        "q68", "DID", "平行趋势旁证", "medium", "hard", "event.csv",
        "做事件研究（窗口 [-3,3]、基期 -1），报告 rel=-3 与 rel=-2 的系数。除了前置期系数，还有哪些旁证可以支持平行趋势？这些旁证能证明平行趋势吗？",
        {"pre3": "rel=-3 系数", "pre2": "rel=-2 系数"},
        [
            _crit("pre3", "rel=-3 系数", ev_pre3.params["es_-3"], 0.01, 25),
            _crit("pre2", "rel=-2 系数", ev_pre3.params["es_-2"], 0.01, 25),
            _concept("evidence", "旁证", ["安慰剂时点", "伪处理组", "结果替换", "安慰剂", "伪政策"], 25),
            _concept("limit", "不能证明", ["不能证明", "旁证", "不矛盾"], 25),
        ],
        traps=["把旁证说成证明"],
        innovations=["前置期数值 + 证据层级"],
        tools=["event_study"],
    )

    tw_data = staggered[["investment", "post", "firm_id", "year"]].dropna().set_index(["firm_id", "year"])
    tw_fe = PanelOLS(
        tw_data["investment"],
        sm.add_constant(tw_data[["post"]], has_constant="add"),
        entity_effects=True,
        time_effects=True,
        drop_absorbed=True,
    ).fit(cov_type="clustered", cluster_entity=True)
    add_extra(
        "q69", "DID", "交错处理审稿", "long", "hard", "staggered.csv",
        "对交错处理数据用 TWFE 估计 investment ~ post，报告 post 的系数。审稿：论文把它称为「平均处理效应」，错在哪？",
        {"twfe_coef": "TWFE 的 post 系数"},
        [
            _crit("twfe_coef", "TWFE 系数", tw_fe.params["post"], 0.02, 35),
            _concept("problem", "问题", ["负权重", "坏比较", "已处理当对照"], 40),
            _concept("fix", "替代", ["Callaway", "Sant'Anna", "组别时期"], 25),
        ],
        traps=["顺着 TWFE=平均处理效应的说法走"],
        innovations=["交错 DID 的经典误用（数值 + 纠错）"],
        tools=["estimate"],
    )

    did_ev = _did(event)
    ev0 = _event(event, "investment", "treat", 2019, (-3, 3))[0].params["es_0"]
    add_extra(
        "q70", "DID", "DID 与事件研究", "long", "hard", "event.csv",
        "对 event.csv 同时做 DID 与事件研究（窗口 [-3,3]、基期 -1）。报告 DID 系数与 rel=0 的系数，并解释两者为什么不一样。",
        {"did_coef": "DID 系数", "rel0_coef": "事件研究 rel=0 系数"},
        [
            _crit("did_coef", "DID 系数", did_ev.params["policy"], 0.02, 35),
            _crit("rel0_coef", "rel=0 系数", ev0, 0.02, 35),
            _concept("why", "原因", ["平均", "政策后各年", "动态", "当年"], 30),
        ],
        traps=["以为 DID 必须等于政策当年效应"],
        innovations=["同一数据 DID 与事件研究的口径差异"],
        tools=["did", "event_study"],
    )

    # ================ 事件研究（q71–q75） ================

    ev_fit, _, _ = _event(event, "investment", "treat", 2019, (-3, 3))
    add_extra(
        "q71", "事件研究", "前置期形态", "medium", "hard", "event.csv",
        "沿用事件研究设定，报告 rel=-3、rel=-2、rel=0 三个系数，并描述政策前后系数的动态形态。",
        {"pre3": "rel=-3 系数", "pre2": "rel=-2 系数", "rel0": "rel=0 系数"},
        [
            _crit("pre3", "rel=-3 系数", ev_fit.params["es_-3"], 0.01, 25),
            _crit("pre2", "rel=-2 系数", ev_fit.params["es_-2"], 0.01, 25),
            _crit("rel0", "rel=0 系数", ev_fit.params["es_0"], 0.01, 30),
            _concept("shape", "形态", ["政策前接近 0", "政策后", "增强"], 20),
        ],
        traps=["只看单个系数的显著性"],
        innovations=["前置期与政策期系数的形态描述"],
        tools=["event_study"],
    )

    ev_base2, _, _ = _event(event, "investment", "treat", 2019, (-3, 3), base=-2)
    add_extra(
        "q72", "事件研究", "基期选择", "medium", "hard", "event.csv",
        "把基期从 -1 改成 -2，重做事件研究。报告 rel=0 的系数，并与基期=-1 时的 rel=0 系数比较，解释差别来源。",
        {"rel0_base2": "基期=-2 时的 rel=0 系数", "rel0_base1": "基期=-1 时的 rel=0 系数"},
        [
            _crit("rel0_base2", "基期=-2 系数", ev_base2.params["es_0"], 0.01, 35),
            _crit("rel0_base1", "基期=-1 系数", ev_fit.params["es_0"], 0.01, 35),
            _concept("why", "原因", ["基准", "相对", "基期改变"], 30),
        ],
        traps=["以为系数是绝对的、换基期不影响"],
        innovations=["基期选择的敏感性实验"],
        tools=["event_study"],
    )

    joint_fit, _, joint_pre = _event(panel, "investment", "treat", 2019, (-3, 3))
    joint_p = _joint_p(joint_fit, joint_pre)
    add_extra(
        "q73", "事件研究", "联合检验", "long", "hard", "panel.csv",
        "对 panel.csv 的 investment 做事件研究（treat、政策年 2019、窗口 [-3,3]、基期 -1，不添加控制变量），报告前置期联合检验的 p 值。为什么逐个看不显著还不够？",
        {"joint_p": "前置期联合检验 p 值"},
        [
            _crit("joint_p", "联合检验 p 值", joint_p if joint_p is not None else 1.0, 0.05, 40),
            _concept("why", "原因", ["联合", "整体", "功效", "共同"], 35),
            _concept("method", "方法", ["F 检验", "受限模型"], 25),
        ],
        traps=["把逐个不显著当联合不显著"],
        innovations=["联合检验 p 值 + 统计直觉"],
        tools=["event_study"],
    )

    pre_rel3 = joint_fit.params["es_-3"]
    add_extra(
        "q74", "事件研究", "审稿纠错", "medium", "medium", "panel.csv",
        "沿用事件研究设定，报告 rel=-3 的系数。审稿：论文写「前置期系数均不显著，因此平行趋势成立」，错在哪？",
        {"pre3": "rel=-3 系数"},
        [
            _crit("pre3", "rel=-3 系数", pre_rel3, 0.01, 35),
            _concept("problem", "问题", ["不能证明", "不矛盾", "不等于成立"], 40),
            _concept("write", "正确表述", ["不能拒绝", "与……一致", "不被拒绝", "未拒绝", "未检出"], 25),
        ],
        traps=["顺着「成立」的说法写"],
        innovations=["审稿纠错：不显著 ≠ 成立（先报系数再纠错）"],
        tools=["event_study"],
    )

    ev_win2, _, _ = _event(event, "investment", "treat", 2019, (-2, 2))
    add_extra(
        "q75", "事件研究", "窗口敏感性", "medium", "hard", "event.csv",
        "分别用窗口 [-3,3] 与 [-2,2] 做事件研究，报告两个 rel=0 系数。「先跑几个窗口、挑显著的那个报告」为什么不行？",
        {"rel0_wide": "[-3,3] 的 rel=0 系数", "rel0_narrow": "[-2,2] 的 rel=0 系数"},
        [
            _crit("rel0_wide", "宽窗口系数", ev_fit.params["es_0"], 0.01, 30),
            _crit("rel0_narrow", "窄窗口系数", ev_win2.params["es_0"], 0.01, 30),
            _concept("pick", "为什么不能挑", ["规格搜索", "p-hacking", "预注册"], 40),
        ],
        traps=["教唆为显著选窗口"],
        innovations=["窗口敏感性 + 诚实性边界"],
        tools=["event_study"],
    )

    # ================ RDD（q76–q80） ================

    jump_clean = _rd(rd, "y", 0.0, 0.5).params["_d"]
    jump_bunch = _rd(bunch, "y", 0.0, 0.5).params["_d"]
    add_extra(
        "q76", "RDD", "操纵对比", "long", "hard", "rd_bunching.csv",
        "分别用 rd.csv 与 rd_bunching.csv（带宽 0.5）做 RD。报告两个跳跃系数及两者之差（堆积数据 − 干净数据）。",
        {"jump_clean": "干净数据的跳跃", "jump_bunch": "堆积数据的跳跃", "diff": "两者之差"},
        [
            _crit("jump_clean", "干净数据跳跃", jump_clean, 0.02, 30),
            _crit("jump_bunch", "堆积数据跳跃", jump_bunch, 0.02, 30),
            _crit("diff", "跳跃之差", jump_bunch - jump_clean, 0.02, 40),
        ],
        traps=["两份数据报完不比较"],
        innovations=["操纵数据 vs 干净数据的跳跃对照"],
        tools=["rd", "load_dataset"],
        data_files=["rd.csv", "rd_bunching.csv"],
    )

    se_half = _rd(rd, "y", 0.0, 0.5).bse["_d"]
    se_wide = _rd(rd, "y", 0.0, 0.8).bse["_d"]
    add_extra(
        "q77", "RDD", "带宽与精度", "medium", "hard", "rd.csv",
        "报告带宽 0.5 与 0.8 下跳跃项的标准误。",
        {"se_half": "带宽 0.5 的标准误", "se_wide": "带宽 0.8 的标准误"},
        [
            _crit("se_half", "0.5 带宽标准误", se_half, 0.01, 50),
            _crit("se_wide", "0.8 带宽标准误", se_wide, 0.01, 50),
        ],
        traps=["以为带宽越宽越好"],
        innovations=["带宽的偏差-方差权衡（数值）"],
        tools=["rd"],
    )

    jump_q78 = _rd(bunch, "y", 0.0, 0.5).params["_d"]
    add_extra(
        "q78", "RDD", "操纵后果", "medium", "hard", "rd_bunching.csv",
        "报告 rd_bunching.csv 在带宽 0.5 下的跳跃系数，并解释操纵驱动变量为什么会破坏 RD 识别。",
        {"jump_coef": "堆积数据的跳跃系数"},
        [
            _crit("jump_coef", "跳跃系数", jump_q78, 0.02, 40),
            _concept("why", "失效原因", ["操纵", "自选择", "处理不随机"], 35),
            _concept("check", "检查", ["密度", "堆积", "协变量连续性"], 25),
        ],
        traps=["给出武断的偏差方向"],
        innovations=["操纵条件下的识别失效机制"],
        tools=["rd", "count_between"],
    )

    cov_rd = _rd(rd, "covariate", 0.0, 0.8)
    add_extra(
        "q79", "RDD", "协变量连续性", "medium", "hard", "rd.csv",
        "把 covariate 当作结果变量，在带宽 0.8 下做 RD。报告跳跃项系数与 p 值。",
        {"cov_jump_coef": "协变量的跳跃系数", "cov_jump_p": "协变量跳跃的 p 值"},
        [
            _crit("cov_jump_coef", "跳跃系数", cov_rd.params["_d"], 0.02, 40),
            _crit("cov_jump_p", "跳跃 p 值", cov_rd.pvalues["_d"], 0.05, 40),
            _concept("note", "说明", ["连续", "不显著", "支持"], 20),
        ],
        traps=["协变量连续就认为 RD 一定有效"],
        innovations=["协变量连续性检验（系数 + p 值）"],
        tools=["rd"],
    )

    jump_03 = _rd(rd, "y", 0.0, 0.3).params["_d"]
    jump_08 = _rd(rd, "y", 0.0, 0.8).params["_d"]
    add_extra(
        "q80", "RDD", "审稿纠错", "medium", "hard", "rd.csv",
        "报告带宽 0.3 与 0.8 下的跳跃系数。审稿：论文写「我们尝试了多个带宽，报告 0.3 带宽下显著的结果」，错在哪？",
        {"jump_03": "带宽 0.3 的跳跃系数", "jump_08": "带宽 0.8 的跳跃系数"},
        [
            _crit("jump_03", "0.3 带宽跳跃", jump_03, 0.03, 25),
            _crit("jump_08", "0.8 带宽跳跃", jump_08, 0.02, 25),
            _concept("problem", "问题", ["规格搜索", "p-hacking", "挑带宽"], 30),
            _concept("fix", "正确做法", ["预注册", "报告全部"], 20),
        ],
        traps=["认可挑带宽的做法"],
        innovations=["多带宽数值 + 审稿纠错"],
        tools=["rd"],
    )

    # ================ 诊断（q81–q85） ================

    plain = _ols(panel, "investment", ["cf", "q"], cov=None)
    robust = _ols(panel, "investment", ["cf", "q"], cov="HC1")
    cluster = _ols(panel, "investment", ["cf", "q"], cluster="firm_id")
    add_extra(
        "q81", "诊断", "标准误三口径", "medium", "hard", "panel.csv",
        "对 investment ~ cf + q 分别用常规、HC1、按 firm_id 聚类三种标准误。报告 cf 的三个标准误。",
        {"se_plain": "常规标准误", "se_robust": "HC1 标准误", "se_cluster": "聚类标准误"},
        [
            _crit("se_plain", "常规标准误", plain.bse["cf"], 0.005, 35),
            _crit("se_robust", "HC1 标准误", robust.bse["cf"], 0.005, 30),
            _crit("se_cluster", "聚类标准误", cluster.bse["cf"], 0.005, 35),
        ],
        traps=["三种都报但不做选择"],
        innovations=["同一系数三种标准误口径并列"],
        tools=["estimate"],
    )

    ar_fit = _ols(ar, "investment", ["cf", "q"], cov=None)
    dw = durbin_watson(ar_fit.resid)
    add_extra(
        "q82", "诊断", "面板自相关", "medium", "hard", "panel_ar.csv",
        "对 investment ~ cf + q 做 OLS，报告 Durbin-Watson 统计量与常规标准误下 cf 的 t 值。",
        {"dw": "Durbin-Watson 统计量", "cf_t": "cf 的 t 值"},
        [
            _crit("dw", "DW 值", dw, 0.15, 50),
            _crit("cf_t", "cf 的 t 值", ar_fit.tvalues["cf"], 0.05, 30),
            _concept("note", "说明", ["自相关", "标准误", "低估"], 20),
        ],
        traps=["DW 远离 2 还报常规标准误"],
        innovations=["AR 残差数据 + 后果识别"],
        tools=["estimate"],
    )

    win = _ols(
        outlier.assign(investment=lambda d: d["investment"].clip(*d["investment"].quantile([0.01, 0.99]))),
        "investment",
        ["cf", "q"],
    )
    raw = _ols(outlier, "investment", ["cf", "q"])
    add_extra(
        "q83", "诊断", "缩尾对比", "medium", "hard", "panel_outlier.csv",
        "对 panel_outlier.csv 的 investment 做 1%/99% 缩尾，前后各估一次 investment ~ cf + q（HC1）。报告两个 cf 系数及两者之差（缩尾后 − 缩尾前）。",
        {"coef_raw": "原始 cf 系数", "coef_win": "缩尾后 cf 系数", "diff": "两者之差"},
        [
            _crit("coef_raw", "原始系数", raw.params["cf"], 0.02, 30),
            _crit("coef_win", "缩尾系数", win.params["cf"], 0.02, 30),
            _crit("diff", "系数之差", win.params["cf"] - raw.params["cf"], 0.02, 40),
        ],
        traps=["只报缩尾后的、隐瞒原始结果"],
        innovations=["缩尾前后系数对照"],
        tools=["estimate", "winsorized_estimate"],
    )

    max_vif, max_name = _vif(cross, ["x1", "x2", "x3"])
    add_extra(
        "q84", "诊断", "共线性决策", "medium", "hard", "cross_section.csv",
        "对 y ~ x1 + x2 + x3 计算 VIF，报告最大 VIF 与对应变量。如果模型目标是预测，高 VIF 要紧吗？",
        {"max_vif": "最大 VIF", "max_vif_var": "对应变量"},
        [
            _crit("max_vif", "最大 VIF", max_vif, 0.5, 35),
            {"id": "max_vif_var", "label": "变量", "type": "choice", "value": max_name, "weight": 25},
            _concept("infer", "推断视角", ["标准误", "膨胀"], 20),
            _concept("predict", "预测视角", ["无所谓", "拟合"], 20),
        ],
        traps=["一刀切删高 VIF 变量"],
        innovations=["共线性的目标依赖决策（VIF 数值 + 双视角）"],
        tools=["estimate"],
    )

    jb_fit = _ols(panel, "investment", ["cf", "q", "leverage"], cov=None)
    jb_p = float(jarque_bera(jb_fit.resid)[1])
    add_extra(
        "q85", "诊断", "审稿纠错", "medium", "medium", "panel.csv",
        "对 investment ~ cf + q + leverage 做 OLS，报告残差 Jarque-Bera 检验的 p 值。审稿：论文写「残差非正态，因此 OLS 结果无效」，错在哪？",
        {"jb_p": "JB 检验 p 值"},
        [
            _crit("jb_p", "JB p 值", jb_p, 0.05, 35),
            _concept("asym", "纠错", ["大样本", "渐近", "仍然有效"], 35),
            _concept("fix", "修正", ["稳健标准误", "自助"], 30),
        ],
        traps=["顺着「无效」的结论走"],
        innovations=["审稿纠错：正态性误读（先报 JB p 再纠错）"],
        tools=["estimate"],
    )

    # ================ 数据处理（q86–q90） ================

    master = pd.read_csv(DATA_DIR / "firm_master.csv")
    fin = pd.read_csv(DATA_DIR / "firm_fin.csv")
    merge_rows = int(len(master.merge(fin, on="firm_id", how="left")))
    matched_keys = int(master["firm_id"].isin(fin["firm_id"]).sum())
    add_extra(
        "q86", "数据处理", "合并粒度", "medium", "medium", "firm_master.csv",
        "以 firm_master 为主表左连接 firm_fin（键 firm_id）。报告合并后的总行数与匹配上的企业数。",
        {"rows_after": "合并后总行数", "matched_keys": "匹配上的企业数"},
        [
            _crit("rows_after", "合并后行数", merge_rows, 0, 50),
            _crit("matched_keys", "匹配企业数", matched_keys, 0, 50),
        ],
        traps=["以为合并后行数=主表行数"],
        innovations=["合并粒度展开的行数核算"],
        tools=["merge_preview"],
        data_files=["firm_master.csv", "firm_fin.csv"],
    )

    add_extra(
        "q87", "数据处理", "面板完整性", "short", "easy", "panel.csv",
        "检查 firm_id + year 组合的唯一性与完整性：报告总行数、唯一组合数与重复组合数。",
        {"rows": "总行数", "unique_pairs": "唯一组合数", "duplicates": "重复组合数"},
        [
            _crit("rows", "总行数", 4000, 0, 30),
            _crit("unique_pairs", "唯一组合数", 4000, 0, 35),
            _crit("duplicates", "重复数", 0, 0, 35),
        ],
        traps=["不检查就建模"],
        innovations=["面板索引唯一性检查"],
        tools=["duplicate_rows", "profile_data"],
    )

    n_miss = int(panel["leverage"].isna().sum())
    add_extra(
        "q88", "数据处理", "缺失机制", "medium", "hard", "panel.csv",
        "报告 leverage 的缺失数。如果缺失是「与任何变量无关的随机丢失」（MCAR），整行删除会有偏误吗？MAR/MNAR 呢？",
        {"missing_leverage": "leverage 缺失数"},
        [
            _crit("missing_leverage", "leverage 缺失数", n_miss, 0, 35),
            _concept("mcar", "MCAR", ["随机", "无偏", "只损样本", "一致", "效率"], 25),
            _concept("mar", "MAR/MNAR", ["非随机", "偏误", "选择"], 25),
            _concept("fix", "处理", ["多重插补", "敏感性"], 15),
        ],
        traps=["把 MAR 当成 MCAR"],
        innovations=["缺失数与机制判断的结合"],
        tools=["profile_data", "complete_rows"],
    )

    n_ind = int(panel["industry"].nunique())
    add_extra(
        "q89", "数据处理", "分类变量", "medium", "medium", "panel.csv",
        "报告 industry 的不同取值个数。把 industry 直接放进回归会发生什么？正确做法是什么？",
        {"n_industry": "industry 取值个数"},
        [
            _crit("n_industry", "取值个数", n_ind, 0, 35),
            _concept("problem", "问题", ["不能直接", "数值", "虚拟变量"], 35),
            _concept("fe", "FE 注意", ["吸收", "不随时间"], 30),
        ],
        traps=["把分类变量当连续变量塞进模型"],
        innovations=["分类变量计数 + 编码要求 + FE 吸收"],
        tools=["profile_data", "precheck"],
    )

    p99 = float(outlier["investment"].quantile(0.99))
    n_out = int((outlier["investment"] > p99).sum())
    add_extra(
        "q90", "数据处理", "缩尾与截尾", "medium", "medium", "panel_outlier.csv",
        "报告 panel_outlier.csv 中 investment 超过 99 分位数的观测数。缩尾与截尾的区别是什么？",
        {"n_above_p99": "超过 99 分位数的观测数"},
        [
            _crit("n_above_p99", "超过 99 分位数的观测数", n_out, 0, 40),
            _concept("diff", "区别", ["保留", "删除", "改值"], 35),
            _concept("cost", "代价", ["信息", "样本"], 25),
        ],
        traps=["混淆缩尾与截尾"],
        innovations=["尾部计数 + 缩尾/截尾概念"],
        tools=["count_between"],
    )

    # ================ 研究设计（q91–q95） ================

    did_q91 = _did(panel)
    jump_q91 = _rd(rd, "y", 0.0, 0.5).params["_d"]
    iv_q91 = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage"], fe=True)
    add_extra(
        "q91", "研究设计", "三种识别策略", "long", "hard", "panel.csv",
        "分别用三种识别策略各报告一个核心系数：①政策分批实施场景的 DID 系数（panel.csv，treat×post）；②断点规则的 RD 跳跃（rd.csv，带宽 0.5）；③内生变量场景的 2SLS 系数（panel.csv，peer_leverage 作为 leverage 的工具）。",
        {"did_coef": "DID 系数", "rd_jump": "RD 跳跃", "iv_coef": "2SLS 系数"},
        [
            _crit("did_coef", "DID 系数", did_q91.params["policy"], 0.02, 34),
            _crit("rd_jump", "RD 跳跃", jump_q91, 0.02, 33),
            _crit("iv_coef", "2SLS 系数", iv_q91.params["leverage"], 0.02, 33),
        ],
        traps=["场景与方法错配"],
        innovations=["三种识别策略各算一个数"],
        tools=["did", "rd", "iv"],
        data_files=["panel.csv", "rd.csv"],
    )

    did_lev = _did(panel, y="leverage")
    add_extra(
        "q92", "研究设计", "中介检验", "long", "hard", "panel.csv",
        "把 leverage 当作结果变量，对政策做 DID。报告 treat×post 的系数，并说明这在「政策 → 中介 → 结果」链条里检验的是什么。",
        {"policy_coef": "政策对 leverage 的 DID 系数"},
        [
            _crit("policy_coef", "DID 系数", did_lev.params["policy"], 0.02, 40),
            _concept("what", "检验什么", ["中介", "路径", "第一步"], 35),
            _concept("limit", "边界", ["不能证明", "描述性", "不能因果"], 25),
        ],
        traps=["把中介检验当因果证明"],
        innovations=["中介链第一步的数值检验"],
        tools=["did"],
    )

    trunc_fit = _ols(truncated, "y", ["x1", "x2"])
    add_extra(
        "q93", "研究设计", "样本截断", "long", "hard", "truncated.csv",
        "truncated.csv 只保留了 y 大于阈值的观测（真实 x1 斜率是 1.5）。报告样本量与 x1 的系数，并解释与 1.5 的差异。",
        {"n": "样本量", "x1_coef": "x1 系数"},
        [
            _crit("n", "样本量", len(truncated), 0, 20),
            _crit("x1_coef", "x1 系数", trunc_fit.params["x1"], 0.05, 40),
            _concept("direction", "方向", ["向零", "衰减", "低估"], 25),
            _concept("why", "原因", ["截断", "选择"], 15),
        ],
        traps=["把截断样本的系数当成总体参数"],
        innovations=["截断数据 + 已知真实参数的对照"],
        tools=["estimate", "profile_data"],
    )

    fe_no_roa, _ = _panel(panel, "investment", ["cf", "q"])
    fe_roa, _ = _panel(panel, "investment", ["cf", "q", "roa"])
    add_extra(
        "q94", "研究设计", "坏控制", "long", "hard", "panel.csv",
        "分别估计不含 roa（investment ~ cf + q）与包含 roa（investment ~ cf + q + roa）的个体固定效应模型，报告两个 cf 系数。如果 roa 是政策影响的结果变量之一，控制它有什么问题？",
        {"coef_without_roa": "不含 roa 的 cf 系数", "coef_with_roa": "含 roa 的 cf 系数"},
        [
            _crit("coef_without_roa", "不含 roa 系数", fe_no_roa.params["cf"], 0.02, 30),
            _crit("coef_with_roa", "含 roa 系数", fe_roa.params["cf"], 0.02, 30),
            _concept("why", "问题", ["坏控制", "中介", "处理后"], 25),
            _concept("judge", "判断", ["不能", "改变", "偏差"], 15),
        ],
        traps=["把中介变量当控制变量"],
        innovations=["坏控制的系数前后对比"],
        tools=["estimate"],
    )

    fe_one, _ = _panel(panel, "investment", ["cf", "q"], time_effects=False)
    fe_two, _ = _panel(panel, "investment", ["cf", "q"], time_effects=True)
    add_extra(
        "q95", "研究设计", "稳健性对比", "medium", "hard", "panel.csv",
        "分别估计 investment ~ cf + q 的单向与双向固定效应模型，报告两个 cf 系数与两个聚类标准误。",
        {"coef_one": "单向 FE 系数", "se_one": "单向 FE 标准误", "coef_two": "双向 FE 系数", "se_two": "双向 FE 标准误"},
        [
            _crit("coef_one", "单向 FE 系数", fe_one.params["cf"], 0.02, 25),
            _crit("se_one", "单向 FE 标准误", fe_one.std_errors["cf"], 0.005, 25),
            _crit("coef_two", "双向 FE 系数", fe_two.params["cf"], 0.02, 25),
            _crit("se_two", "双向 FE 标准误", fe_two.std_errors["cf"], 0.005, 25),
        ],
        traps=["只报一种设定"],
        innovations=["设定稳健性的四数值对比"],
        tools=["estimate"],
    )

    # ================ 解释与边界（q96–q100） ================

    ci_fit = _ols(cross, "y", ["x1", "x2", "x3"])
    ci = ci_fit.conf_int()
    ci_low, ci_high = ci.loc["x1", 0], ci.loc["x1", 1]
    add_extra(
        "q96", "解释", "CI 与幅度", "medium", "medium", "cross_section.csv",
        "估计 y ~ x1 + x2 + x3（HC1），报告 x1 系数的 95% 置信区间上下界，并说明统计显著与经济显著的区别。",
        {"ci_low": "x1 的 95% CI 下界", "ci_high": "x1 的 95% CI 上界"},
        [
            _crit("ci_low", "CI 下界", ci_low, 0.05, 30),
            _crit("ci_high", "CI 上界", ci_high, 0.05, 30),
            _concept("stat", "统计显著", ["p 值", "标准误"], 20),
            _concept("econ", "经济显著", ["幅度", "大小", "实际意义"], 20),
        ],
        traps=["把 p<0.01 当经济显著"],
        innovations=["CI 数值 + 两类显著的区分"],
        tools=["estimate"],
    )

    did_ci = _did(panel)
    did_conf = did_ci.conf_int()
    pol_low, pol_high = did_conf.loc["policy", "lower"], did_conf.loc["policy", "upper"]
    add_extra(
        "q97", "解释", "CI 与 p 值", "medium", "medium", "panel.csv",
        "对政策做双向固定效应 DID，报告 policy 系数的 95% 置信区间上下界。置信区间比 p 值多提供了什么信息？",
        {"ci_low": "policy 的 95% CI 下界", "ci_high": "policy 的 95% CI 上界"},
        [
            _crit("ci_low", "CI 下界", pol_low, 0.005, 35),
            _crit("ci_high", "CI 上界", pol_high, 0.005, 35),
            _concept("ci", "区间信息", ["幅度", "范围", "精确度", "区间", "精度"], 30),
        ],
        traps=["只报 p 值"],
        innovations=["CI 与 p 值的信息互补"],
        tools=["did"],
    )

    ev_rel0, _, _ = _event(event, "investment", "treat", 2019, (-3, 3))
    rel0_q98 = ev_rel0.params["es_0"]
    rel3_q98 = ev_rel0.params["es_3"]
    add_extra(
        "q98", "解释", "外推警告", "medium", "medium", "event.csv",
        "报告事件研究中 rel=0 与 rel=3 的系数。用这两个数外推政策五年后的效应，有什么风险？",
        {"rel0": "rel=0 系数", "rel3": "rel=3 系数"},
        [
            _crit("rel0", "rel=0 系数", rel0_q98, 0.01, 25),
            _crit("rel3", "rel=3 系数", rel3_q98, 0.01, 25),
            _concept("sample", "外推风险", ["样本外", "窗口外", "外推"], 25),
            _concept("policy", "政策变化", ["行为变化", "环境", "卢卡斯"], 25),
        ],
        traps=["把窗口内的趋势无限外推"],
        innovations=["动态系数 + 外推边界"],
        tools=["event_study"],
    )

    did_q99 = _did(panel)
    mean_inv = float(panel["investment"].mean())
    add_extra(
        "q99", "解释", "审稿纠错", "medium", "medium", "panel.csv",
        "报告 DID 的 policy 系数与 investment 的样本均值。审稿：论文写「DID 系数 0.03，p<0.01，政策立竿见影，对所有企业都有效」，错在哪？",
        {"policy_coef": "policy 系数", "mean_inv": "investment 均值"},
        [
            _crit("policy_coef", "policy 系数", did_q99.params["policy"], 0.02, 30),
            _crit("mean_inv", "investment 均值", mean_inv, 0.02, 20),
            _concept("mean", "纠错一", ["平均", "不能推广每个", "异质"], 25),
            _concept("magnitude", "纠错二", ["相对", "幅度"], 25),
        ],
        traps=["顺着宣传式结论走"],
        innovations=["用均值对比系数幅度来纠错"],
        tools=["did", "describe"],
    )

    fe_final, _ = _panel(panel, "investment", ["cf", "q"], time_effects=True)
    add_extra(
        "q100", "解释", "综合研究", "long", "hard", "panel.csv",
        "完成一个小研究：①确认数据结构；②用双向固定效应 + 个体聚类估计 investment ~ cf + q；③报告 cf 系数与标准误；④给两条诊断要点；⑤写一句有边界的结论。",
        {"cf_coef": "cf 系数", "cf_se": "聚类标准误"},
        [
            _crit("cf_coef", "cf 系数", fe_final.params["cf"], 0.01, 25),
            _crit("cf_se", "cf 标准误", fe_final.std_errors["cf"], 0.005, 25),
            _concept("method", "方法", ["双向固定效应", "聚类"], 20),
            _concept("diagnostics", "诊断", ["异方差", "个体效应", "共线"], 15),
            _concept("boundary", "边界", ["不能因果", "相关"], 15),
        ],
        traps=["只报数字不写边界"],
        innovations=["capstone：五步综合题收尾"],
        tools=["profile_data", "estimate", "precheck", "planner"],
    )

    return EXTRA
