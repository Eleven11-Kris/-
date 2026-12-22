"""q51–q100：期末 benchmark 的坑点与创新扩展。

设计目标（对应期末「加分项」思路）：
- 坑点：弱工具、四格缺失、截断样本、AR 残差、伪政策、bunching、坏控制……
- 创新题型：审稿纠错（给错误结论让 agent 挑错）、多口径对比（三种 SE / 强弱工具 /
  两种带宽 / 两种基期）、伪政策安慰剂、capstone 综合题。
- 可解性：每道题标注 `tools` 字段 = 解答所需的 harness 工具名；
  所有数值标准答案仍由独立 statsmodels / linearmodels 实现计算。

编号从 q51 开始，与 build_questions.py 的 50 道基础题拼成 100 道。
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.api as sm
from linearmodels.panel import PanelOLS
from statsmodels.stats.stattools import durbin_watson

from benchmark.build_questions import _all, _concept, _crit, _did, _event, _iv, _ols, _panel, _rd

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

    # ================ OLS 与解释（q51–q55） ================

    add_extra(
        "q51", "OLS", "审稿纠错", "short", "medium", "cross_section.csv",
        "审稿：学生报告「y 对 x1 的 OLS 系数为 0.652（p<0.01），说明 x1 使 y 平均增加 0.652」。请指出至少两处问题。",
        {},
        [
            _concept("causal", "因果措辞", ["不能", "相关", "因果", "使"], 40),
            _concept("omitted", "遗漏变量", ["遗漏", "x2", "控制"], 30),
            _concept("sig", "显著性≠幅度", ["显著", "不等于", "经济含义"], 30),
        ],
        traps=["顺着学生的因果说法答题"],
        innovations=["审稿纠错：整段结论挑错，而不是答一个数字"],
        tools=[],
    )

    alone = _ols(cross, "y", ["x1"])
    full = _ols(cross, "y", ["x1", "x2", "x3"])
    add_extra(
        "q52", "OLS", "设定对比", "medium", "medium", "cross_section.csv",
        "分别估计 y ~ x1 与 y ~ x1 + x2 + x3（均用 HC1）。报告两个 x1 系数，并解释变化方向与原因。",
        {"coef_alone": "单变量回归的 x1 系数", "coef_full": "加入 x2、x3 后的 x1 系数"},
        [
            _crit("coef_alone", "单变量系数", alone.params["x1"], 0.05, 25),
            _crit("coef_full", "多变量系数", full.params["x1"], 0.05, 25),
            _concept("why", "原因", ["遗漏", "相关", "x2"], 30),
            _concept("method", "方法", ["OLS", "HC1", "稳健"], 20),
        ],
        traps=["只报一个系数不比较"],
        innovations=["同题双口径对比：一个变量两种设定"],
        tools=["estimate"],
    )

    semi = _ols(cross, "log_y", ["high_tech", "x1", "x2"])
    add_extra(
        "q53", "OLS", "半弹性", "short", "medium", "cross_section.csv",
        "估计 log_y ~ high_tech + x1 + x2（HC1）。报告 high_tech 的系数，并说明它对应的百分比含义。",
        {"high_tech_coef": "high_tech 的系数"},
        [
            _crit("high_tech_coef", "high_tech 系数", semi.params["high_tech"], 0.03, 50),
            _concept("interp", "解释", ["百分比", "%", "近似"], 35),
            _concept("method", "方法", ["对数", "log", "半弹性", "虚拟变量"], 15),
        ],
        traps=["把虚拟变量系数读成水平变化"],
        innovations=["虚拟变量 + 对数结果的半弹性解释"],
        tools=["estimate"],
    )

    inter = _ols(cross, "y", ["x1", "high_tech", "x1_high", "x2", "x3"])
    me1 = inter.params["x1"] + inter.params["x1_high"]
    add_extra(
        "q54", "OLS", "交互边际效应", "medium", "hard", "cross_section.csv",
        "控制 x2、x3，估计 y ~ x1 + high_tech + x1×high_tech（HC1）。分别报告 high_tech=1 与 high_tech=0 时 x1 的边际效应，以及两者之差。",
        {"me1": "high_tech=1 的边际效应", "me0": "high_tech=0 的边际效应", "diff": "两者之差"},
        [
            _crit("me1", "high_tech=1 边际效应", me1, 0.05, 30),
            _crit("me0", "high_tech=0 边际效应", inter.params["x1"], 0.05, 30),
            _crit("diff", "边际效应之差", inter.params["x1_high"], 0.03, 20),
            _concept("interp", "解释", ["交互", "条件", "组间差异"], 20),
        ],
        traps=["把交互项系数当成某一组的边际效应"],
        innovations=["边际效应两问 + 差值：交互项的正确读法"],
        tools=["estimate"],
    )

    add_extra(
        "q55", "OLS", "审稿纠错", "short", "easy", "panel.csv",
        "审稿：某报告写了两句话：①「R²=0.9，所以模型很好」；②「p=0.06，说明 X 没有效应」。分别指出问题。",
        {},
        [
            _all("r2", "R² 问题", [["过拟合", "变量多"], ["因果", "识别"], ["拟合", "不等于"]], 50),
            _all("p", "p 值问题", [["不显著", "不等于没有"], ["功效", "样本"], ["证据不足"]], 50),
        ],
        traps=["只批一句漏一句"],
        innovations=["双结论联合审稿"],
        tools=[],
    )

    # ================ 面板模型（q56–q60） ================

    se_entity = _panel_se(panel, "investment", ["cf", "q"], cluster="entity")
    se_time = _panel_se(panel, "investment", ["cf", "q"], cluster="time")
    add_extra(
        "q56", "面板", "聚类层级", "medium", "hard", "panel.csv",
        "双向固定效应下，分别按个体（firm_id）与按时间（year）聚类。报告 cf 的两种聚类标准误，并说明面板数据应优先用哪一种。",
        {"se_entity": "按个体聚类的标准误", "se_time": "按时间聚类的标准误"},
        [
            _crit("se_entity", "个体聚类标准误", se_entity, 0.005, 30),
            _crit("se_time", "时间聚类标准误", se_time, 0.005, 30),
            _concept("choice", "选择", ["个体", "firm", "公司"], 20),
            _concept("why", "理由", ["组内", "残差", "相关", "层级"], 20),
        ],
        traps=["按时间聚类就万事大吉"],
        innovations=["双聚类层级对比：同一模型两种标准误口径"],
        tools=["estimate"],
    )

    add_extra(
        "q57", "面板", "估计量对比", "short", "medium", "panel.csv",
        "两期面板里，一阶差分估计量与个体固定效应估计量是什么关系？T>2 时两者的差异来自哪里？",
        {},
        [
            _concept("two", "两期", ["两期", "T=2", "等价"], 35),
            _concept("diff", "差异来源", ["组内", "加权", "多期", "使用信息不同"], 35),
            _concept("method", "方法", ["一阶差分", "固定效应", "FE"], 30),
        ],
        traps=["以为 FD 与 FE 永远等价"],
        innovations=["估计量等价性追问"],
        tools=[],
    )

    add_extra(
        "q58", "面板", "动态面板", "short", "hard", "panel.csv",
        "在个体固定效应模型中加入滞后一期的被解释变量，短面板（T 很小）会出现什么问题？如何缓解？",
        {},
        [
            _concept("problem", "问题", ["Nickell", "偏误", "组内", "不一致"], 40),
            _concept("why", "原因", ["滞后", "被解释变量", "固定效应", "短面板"], 30),
            _concept("fix", "缓解", ["GMM", "Arellano", "Bond", "IV"], 30),
        ],
        traps=["以为 FE 加滞后因变量没问题"],
        innovations=["动态面板陷阱（概念边界题）"],
        tools=[],
    )

    add_extra(
        "q59", "面板", "审稿纠错", "short", "medium", "panel.csv",
        "审稿：某报告写「RE 的 R² 比 FE 高，所以用随机效应」。这句话错在哪？",
        {},
        [
            _concept("r2", "R² 不可比", ["R²", "不可比", "组内", "口径"], 35),
            _concept("test", "正确依据", ["Mundlak", "Hausman", "检验"], 30),
            _concept("why", "实质", ["个体效应", "相关", "正交性"], 35),
        ],
        traps=["顺着 R² 比大小的思路走"],
        innovations=["审稿纠错：模型选择的错误依据"],
        tools=[],
    )

    add_extra(
        "q60", "面板", "时间趋势", "short", "hard", "panel.csv",
        "把 year 作为连续解释变量放进「个体 + 时间」双向固定效应模型，会发生什么？应该怎么办？",
        {},
        [
            _concept("absorbed", "被吸收", ["吸收", "共线", "识别", "无法估计"], 45),
            _concept("why", "原因", ["时间固定效应", "年", "线性", "时间趋势"], 25),
            _concept("fix", "正确做法", ["时间固定效应", "不单独放", "交互"], 30),
        ],
        traps=["以为 year 可以作为连续趋势变量保留"],
        innovations=["时间趋势与时间 FE 的共线性陷阱"],
        tools=["estimate"],
    )

    # ================ 工具变量（q61–q65） ================

    iv_strong = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage"], fe=True)
    iv_weak = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["weak_iv"], fe=True)
    add_extra(
        "q61", "IV", "强弱工具对比", "long", "hard", "panel.csv",
        "分别用 peer_leverage 与 weak_iv 作为 leverage 的工具，做 FE-2SLS。报告两个 leverage 系数，并判断哪个工具可信。",
        {"coef_strong": "强工具下的 2SLS 系数", "coef_weak": "弱工具下的 2SLS 系数"},
        [
            _crit("coef_strong", "强工具系数", iv_strong.params["leverage"], 0.02, 30),
            _crit("coef_weak", "弱工具系数", iv_weak.params["leverage"], 0.2, 25),
            _concept("judge", "判断", ["强工具", "第一阶段", "F", "弱工具不可信"], 25),
            _concept("why", "原因", ["相关性", "偏误", "标准误"], 20),
        ],
        traps=["两个系数都报出来但不做取舍"],
        innovations=["同一内生变量两套工具并列对比"],
        tools=["iv"],
    )

    add_extra(
        "q62", "IV", "工具条件", "short", "medium", "panel.csv",
        "一个有效的工具变量需要满足哪两个条件？其中哪个可以被数据检验、哪个不能？",
        {},
        [
            _concept("relevance", "相关性", ["相关", "第一阶段", "F"], 30),
            _concept("excl", "排除性", ["排除性", "外生", "只通过内生变量"], 40),
            _concept("testable", "可检验性", ["第一个可检验", "排除性不可检验", "F"], 30),
        ],
        traps=["以为过度识别检验能证明排除性"],
        innovations=["工具变量条件与可检验性"],
        tools=[],
    )

    add_extra(
        "q63", "IV", "审稿纠错", "short", "medium", "panel.csv",
        "审稿：某报告写「第一阶段 F=192>10，证明工具变量是外生的」。这句话错在哪？",
        {},
        [
            _concept("f_means", "F 只测相关", ["F", "相关", "不证明", "外生"], 50),
            _concept("excl_arg", "排除性论证", ["经济论证", "制度", "不能统计检验"], 35),
            _concept("limit", "边界", ["过度识别", "也不能", "完全"], 15),
        ],
        traps=["默认 F 大 = 工具好"],
        innovations=["审稿纠错：最常见的第一阶段 F 误读"],
        tools=[],
    )

    iv_one = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage"], fe=True)
    iv_two = _iv(panel, "investment", ["cf", "q"], ["leverage"], ["peer_leverage", "peer_leverage2"], fe=True)
    add_extra(
        "q64", "IV", "工具数量", "long", "hard", "panel.csv",
        "比较「一个工具」与「两个工具」的 FE-2SLS：报告两种设定下 leverage 的标准误。加入第二个工具后标准误变小了吗？为什么？",
        {"se_one": "单工具标准误", "se_two": "双工具标准误"},
        [
            _crit("se_one", "单工具标准误", iv_one.std_errors["leverage"], 0.02, 35),
            _crit("se_two", "双工具标准误", iv_two.std_errors["leverage"], 0.02, 35),
            _concept("why", "原因", ["不必然", "几乎不变", "信息重叠", "第二个工具噪声"], 30),
        ],
        traps=["以为工具越多、标准误一定越小"],
        innovations=["工具数量与效率的实证检验：多不等于好"],
        tools=["iv"],
    )

    add_extra(
        "q65", "IV", "模型选择", "short", "hard", "panel.csv",
        "DWH 检验不拒绝「leverage 外生」时，应该用 OLS 还是 2SLS？为什么？这个结论有什么风险？",
        {},
        [
            _concept("choice", "选择", ["OLS", "不用 IV", "更有效"], 40),
            _concept("why", "理由", ["2SLS", "白丢效率", "方差大"], 30),
            _concept("risk", "风险", ["检验功效", "不证明外生", "样本"], 30),
        ],
        traps=["DWH 不显著就无条件相信 OLS"],
        innovations=["检验不拒绝时的正确决策与风险边界"],
        tools=[],
    )

    # ================ DID（q66–q70） ================

    add_extra(
        "q66", "DID", "四格缺失", "medium", "hard", "did_missing_cell.csv",
        "did_missing_cell.csv 里删掉了处理组政策前的观测。尝试做 treat×post 的 DID，会发生什么？为什么？",
        {},
        [
            _concept("missing", "四格缺失", ["处理组", "前期", "没有观测", "四格"], 45),
            _concept("why", "不可估", ["无法估计", "交乘", "缺失", "需要"], 35),
            _concept("fix", "怎么办", ["补数据", "换设计", "放弃"], 20),
        ],
        traps=["报一个看似正常的 DID 系数"],
        innovations=["数据结构陷阱：先让工具报错、再解释"],
        tools=["did", "profile_data"],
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
            _crit("fake_coef", "伪政策系数", fake_did.params["policy2"], 0.02, 40),
            _concept("judge", "判断", ["接近 0", "不显著", "安慰剂"], 30),
            _concept("meaning", "意义", ["政策前无差异", "支持", "排除预期效应"], 30),
        ],
        traps=["伪政策系数显著还硬说支持"],
        innovations=["安慰剂检验：样本截到真政策前 + 假政策时点"],
        tools=["did"],
    )

    add_extra(
        "q68", "DID", "平行趋势旁证", "short", "hard", "panel.csv",
        "除了事件研究的前置期系数，还有哪些「旁证」可以用来支持平行趋势？这些旁证能证明平行趋势吗？",
        {},
        [
            _concept("evidence", "旁证", ["安慰剂时点", "伪处理组", "结果替换"], 40),
            _concept("limit", "不能证明", ["不能证明", "旁证", "不矛盾"], 40),
            _concept("method", "方法", ["事件研究", "前置期", "安慰剂"], 20),
        ],
        traps=["把旁证说成证明"],
        innovations=["平行趋势的证据层级"],
        tools=[],
    )

    add_extra(
        "q69", "DID", "审稿纠错", "short", "hard", "staggered.csv",
        "审稿：论文对交错处理数据用 TWFE，得到系数 0.017，并声称这是「平均处理效应」。问题在哪？",
        {},
        [
            _concept("problem", "问题", ["负权重", "坏比较", "已处理当对照"], 45),
            _concept("hetero", "异质性", ["异质", "时变", "效应不同"], 25),
            _concept("fix", "替代", ["Callaway", "Sant'Anna", "Sun", "Abraham", "组别时期"], 30),
        ],
        traps=["顺着 TWFE=平均处理效应的说法走"],
        innovations=["审稿纠错：交错 DID 的经典误用"],
        tools=[],
    )

    did_ev = _did(event)
    ev0 = _event(event, "investment", "treat", 2019, (-3, 3))[0].params["es_0"]
    add_extra(
        "q70", "DID", "DID 与事件研究", "long", "hard", "event.csv",
        "对 event.csv 同时做 DID 与事件研究（窗口 [-3,3]、基期 -1）。报告 DID 系数与 rel=0 的系数，并解释两者为什么不一样。",
        {"did_coef": "DID 系数", "rel0_coef": "事件研究 rel=0 系数"},
        [
            _crit("did_coef", "DID 系数", did_ev.params["policy"], 0.02, 30),
            _crit("rel0_coef", "rel=0 系数", ev0, 0.02, 30),
            _concept("why", "原因", ["平均", "政策后各年", "动态", "当年"], 40),
        ],
        traps=["以为 DID 必须等于政策当年效应"],
        innovations=["同一数据 DID 与事件研究的口径差异"],
        tools=["did", "event_study"],
    )

    # ================ 事件研究（q71–q75） ================

    ev_fit, _, _ = _event(event, "investment", "treat", 2019, (-3, 3))
    add_extra(
        "q71", "事件研究", "前置期趋势", "medium", "hard", "event.csv",
        "沿用事件研究设定，报告 rel=-3 与 rel=-2 的系数。它们是否呈现「越接近政策期越大」的趋势？这对平行趋势意味着什么？",
        {"pre3": "rel=-3 系数", "pre2": "rel=-2 系数"},
        [
            _crit("pre3", "rel=-3 系数", ev_fit.params["es_-3"], 0.01, 25),
            _crit("pre2", "rel=-2 系数", ev_fit.params["es_-2"], 0.01, 25),
            _concept("trend", "趋势判断", ["趋势", "递增", "递减", "接近 0"], 30),
            _concept("meaning", "含义", ["平行趋势", "前置期", "政策前"], 20),
        ],
        traps=["只看单个系数的显著性"],
        innovations=["前置期系数的「形态」判断"],
        tools=["event_study"],
    )

    ev_base2, _, _ = _event(event, "investment", "treat", 2019, (-3, 3), base=-2)
    add_extra(
        "q72", "事件研究", "基期选择", "medium", "hard", "event.csv",
        "把基期从 -1 改成 -2，重做事件研究。报告 rel=0 的系数，并解释它与基期=-1 时的差别是什么造成的。",
        {"rel0_base2": "基期=-2 时的 rel=0 系数"},
        [
            _crit("rel0_base2", "rel=0 系数", ev_base2.params["es_0"], 0.01, 45),
            _concept("why", "原因", ["基准", "相对", "基期改变"], 35),
            _concept("method", "方法", ["事件研究", "基期"], 20),
        ],
        traps=["以为系数是绝对的、换基期不影响"],
        innovations=["基期选择的敏感性实验"],
        tools=["event_study"],
    )

    add_extra(
        "q73", "事件研究", "联合检验", "short", "hard", "event.csv",
        "为什么只看「每个前置期系数都不显著」不够，还要做前置期联合检验？",
        {},
        [
            _concept("joint", "联合检验", ["联合", "整体", "共同"], 40),
            _concept("why", "原因", ["逐个", "功效", "多重", "共同趋势"], 40),
            _concept("method", "方法", ["F 检验", "受限模型"], 20),
        ],
        traps=["把逐个不显著当联合不显著"],
        innovations=["单个 vs 联合检验的统计直觉"],
        tools=[],
    )

    add_extra(
        "q74", "事件研究", "审稿纠错", "short", "medium", "event.csv",
        "审稿：论文写「前置期系数均不显著，因此平行趋势成立」。这句话的问题是什么？",
        {},
        [
            _concept("problem", "问题", ["不能证明", "不矛盾", "不等于成立"], 45),
            _concept("why", "原因", ["功效", "样本", "噪声"], 35),
            _concept("write", "正确表述", ["不能拒绝", "与……一致"], 20),
        ],
        traps=["顺着「成立」的说法写"],
        innovations=["审稿纠错：不显著 ≠ 成立"],
        tools=[],
    )

    add_extra(
        "q75", "事件研究", "窗口选择", "short", "hard", "event.csv",
        "事件窗口选宽还是选窄？各自的代价是什么？「先跑几个窗口、挑显著的那个报告」为什么不行？",
        {},
        [
            _concept("wide", "宽窗口", ["其他政策", "混淆", "结构变化"], 30),
            _concept("narrow", "窄窗口", ["功效", "样本", "期数"], 25),
            _concept("pick", "挑选问题", ["规格搜索", "p-hacking", "预注册", "不诚实"], 45),
        ],
        traps=["教唆为显著选窗口"],
        innovations=["窗口选择的诚实性边界"],
        tools=[],
    )

    # ================ RDD（q76–q80） ================

    jump_clean = _rd(rd, "y", 0.0, 0.5).params["_d"]
    jump_bunch = _rd(bunch, "y", 0.0, 0.5).params["_d"]
    add_extra(
        "q76", "RDD", "操纵对比", "long", "hard", "rd_bunching.csv",
        "分别用 rd.csv 与 rd_bunching.csv（带宽 0.5）做 RD。报告两个跳跃系数，并说明两者差异的可能原因。",
        {"jump_clean": "干净数据的跳跃", "jump_bunch": "堆积数据的跳跃"},
        [
            _crit("jump_clean", "干净数据跳跃", jump_clean, 0.02, 25),
            _crit("jump_bunch", "堆积数据跳跃", jump_bunch, 0.02, 25),
            _concept("why", "原因", ["堆积", "操纵", "自选择"], 30),
            _concept("consequence", "后果", ["有偏", "不能因果"], 20),
        ],
        traps=["两份数据报完不比较"],
        innovations=["操纵数据 vs 干净数据的跳跃对照"],
        tools=["rd", "count_between"],
    )

    se_half = _rd(rd, "y", 0.0, 0.5).bse["_d"]
    se_wide = _rd(rd, "y", 0.0, 0.8).bse["_d"]
    add_extra(
        "q77", "RDD", "带宽与精度", "medium", "hard", "rd.csv",
        "比较带宽 0.5 与 0.8 下跳跃项的标准误。哪个更小？为什么？系数估计的偏差朝哪个方向变？",
        {"se_half": "带宽 0.5 的标准误", "se_wide": "带宽 0.8 的标准误"},
        [
            _crit("se_half", "0.5 带宽标准误", se_half, 0.01, 30),
            _crit("se_wide", "0.8 带宽标准误", se_wide, 0.01, 30),
            _concept("tradeoff", "权衡", ["偏差", "方差", "样本"], 40),
        ],
        traps=["以为带宽越宽越好"],
        innovations=["带宽的偏差-方差权衡"],
        tools=["rd"],
    )

    add_extra(
        "q78", "RDD", "操纵后果", "short", "hard", "rd_bunching.csv",
        "若个体能操纵驱动变量以跨过断点（右侧堆积），RD 估计为什么会失效？跳跃估计会向什么方向偏？",
        {},
        [
            _concept("why", "失效原因", ["操纵", "自选择", "处理不随机"], 40),
            _concept("direction", "方向", ["不确定", "有偏", "不能推"], 30),
            _concept("check", "检查", ["密度", "堆积", "协变量连续性"], 30),
        ],
        traps=["给出武断的偏差方向"],
        innovations=["操纵条件下的识别失效机制"],
        tools=[],
    )

    add_extra(
        "q79", "RDD", "模糊断点", "short", "hard", "rd.csv",
        "模糊 RD 与工具变量法是什么关系？模糊 RD 识别出的是哪一类效应？",
        {},
        [
            _concept("iv", "IV 关系", ["工具变量", "IV", "跳跃为工具"], 40),
            _concept("late", "效应类型", ["LATE", "局部", "complier"], 35),
            _concept("limit", "边界", ["断点附近", "不能外推"], 25),
        ],
        traps=["把 fuzzy RD 当 sharp RD 报"],
        innovations=["fuzzy RD 与 IV 的映射关系"],
        tools=[],
    )

    add_extra(
        "q80", "RDD", "审稿纠错", "short", "hard", "rd.csv",
        "审稿：论文写「我们尝试了多个带宽，报告 0.3 带宽下显著的结果」。问题在哪？",
        {},
        [
            _concept("problem", "问题", ["规格搜索", "p-hacking", "挑带宽"], 50),
            _concept("fix", "正确做法", ["预注册", "报告全部", "敏感曲线"], 35),
            _concept("limit", "边界", ["稳健", "主结果"], 15),
        ],
        traps=["认可挑带宽的做法"],
        innovations=["审稿纠错：规格搜索"],
        tools=[],
    )

    # ================ 诊断（q81–q85） ================

    plain = _ols(panel, "investment", ["cf", "q"], cov=None)
    robust = _ols(panel, "investment", ["cf", "q"], cov="HC1")
    cluster = _ols(panel, "investment", ["cf", "q"], cluster="firm_id")
    add_extra(
        "q81", "诊断", "标准误三口径", "medium", "hard", "panel.csv",
        "对 investment ~ cf + q 分别用常规、HC1、按 firm_id 聚类三种标准误。报告 cf 的三个标准误，并说明面板数据该用哪个。",
        {"se_plain": "常规标准误", "se_robust": "HC1 标准误", "se_cluster": "聚类标准误"},
        [
            _crit("se_plain", "常规标准误", plain.bse["cf"], 0.005, 20),
            _crit("se_robust", "HC1 标准误", robust.bse["cf"], 0.005, 20),
            _crit("se_cluster", "聚类标准误", cluster.bse["cf"], 0.005, 20),
            _concept("choice", "选择", ["聚类", "个体", "层级"], 25),
            _concept("why", "理由", ["组内", "相关", "残差"], 15),
        ],
        traps=["三种都报但不做选择"],
        innovations=["同一系数三种标准误口径并列"],
        tools=["estimate"],
    )

    ar_fit = _ols(ar, "investment", ["cf", "q"], cov=None)
    dw = durbin_watson(ar_fit.resid)
    add_extra(
        "q82", "诊断", "面板自相关", "medium", "hard", "panel_ar.csv",
        "panel_ar.csv 的残差有较强的一阶自相关。对 investment ~ cf + q 做 OLS，报告 Durbin-Watson 统计量，并说明后果与修正。",
        {"dw": "Durbin-Watson 统计量"},
        [
            _crit("dw", "DW 值", dw, 0.15, 40),
            _concept("consequence", "后果", ["标准误", "低估", "t 值", "不可靠"], 30),
            _concept("fix", "修正", ["聚类", "稳健", "Newey"], 30),
        ],
        traps=["DW 远离 2 还报常规标准误"],
        innovations=["AR 残差数据 + 后果修正链"],
        tools=["estimate"],
    )

    win = _ols(outlier.assign(investment=lambda d: d["investment"].clip(*d["investment"].quantile([0.01, 0.99]))), "investment", ["cf", "q"])
    raw = _ols(outlier, "investment", ["cf", "q"])
    add_extra(
        "q83", "诊断", "缩尾对比", "medium", "hard", "panel_outlier.csv",
        "对 panel_outlier.csv 的 investment 做 1%/99% 缩尾，前后各估一次 investment ~ cf + q（HC1）。报告两个 cf 系数，并说明异常值的影响。",
        {"coef_raw": "原始 cf 系数", "coef_win": "缩尾后 cf 系数"},
        [
            _crit("coef_raw", "原始系数", raw.params["cf"], 0.02, 25),
            _crit("coef_win", "缩尾系数", win.params["cf"], 0.02, 25),
            _concept("effect", "影响", ["异常值", "拉动", "稳健"], 30),
            _concept("method", "方法", ["缩尾", "winsor", "1%"], 20),
        ],
        traps=["只报缩尾后的、隐瞒原始结果"],
        innovations=["缩尾前后系数对照"],
        tools=["estimate", "winsorized_estimate"],
    )

    add_extra(
        "q84", "诊断", "共线性决策", "short", "hard", "cross_section.csv",
        "VIF 很高是否一定要删变量？如果模型目标是预测，高 VIF 要紧吗？",
        {},
        [
            _concept("infer", "推断视角", ["标准误", "膨胀", "不稳定"], 35),
            _concept("predict", "预测视角", ["无所谓", "拟合", "不影响预测"], 30),
            _concept("fix", "处理", ["不一定删", "合并", "主成分", "理论"], 35),
        ],
        traps=["一刀切删高 VIF 变量"],
        innovations=["共线性的目标依赖决策"],
        tools=["estimate"],
    )

    add_extra(
        "q85", "诊断", "审稿纠错", "short", "easy", "panel.csv",
        "审稿：论文写「Jarque-Bera 检验 p<0.05，残差非正态，因此 OLS 结果无效」。错在哪？",
        {},
        [
            _concept("asym", "渐近有效", ["大样本", "渐近", "中心极限", "仍然有效"], 45),
            _concept("fix", "修正", ["稳健标准误", "自助", "bootstrap"], 25),
            _concept("limit", "边界", ["小样本", "精确推断", "预测区间"], 30),
        ],
        traps=["顺着「无效」的结论走"],
        innovations=["审稿纠错：正态性误读"],
        tools=[],
    )

    # ================ 数据处理（q86–q90） ================

    master = pd.read_csv(DATA_DIR / "firm_master.csv")
    fin = pd.read_csv(DATA_DIR / "firm_fin.csv")
    merge_rows = int(len(master.merge(fin, on="firm_id", how="left")))
    add_extra(
        "q86", "数据处理", "合并粒度", "medium", "medium", "firm_master.csv",
        "以 firm_master 为主表左连接 firm_fin（键 firm_id）。报告合并后的总行数，并解释为什么不是主表的行数。",
        {"rows_after": "合并后总行数"},
        [
            _crit("rows_after", "合并后行数", merge_rows, 0, 45),
            _concept("why", "原因", ["一多", "多年", "粒度", "展开"], 35),
            _concept("check", "检查", ["键", "覆盖率", "粒度"], 20),
        ],
        traps=["以为合并后行数=主表行数"],
        innovations=["合并粒度展开的行数推理"],
        tools=["merge_preview"],
        data_files=["firm_master.csv", "firm_fin.csv"],
    )

    add_extra(
        "q87", "数据处理", "面板完整性", "short", "easy", "panel.csv",
        "检查 firm_id + year 组合的唯一性与完整性：报告重复组合数与唯一组合数。",
        {"duplicates": "重复的 firm-year 组合数", "unique_pairs": "唯一组合数"},
        [
            _crit("duplicates", "重复数", 0, 0, 35),
            _crit("unique_pairs", "唯一组合数", 4000, 0, 35),
            _concept("why", "面板要求", ["唯一", "索引", "粒度"], 30),
        ],
        traps=["不检查就建模"],
        innovations=["面板索引唯一性检查"],
        tools=["duplicate_rows", "profile_data"],
    )

    add_extra(
        "q88", "数据处理", "缺失机制", "short", "hard", "panel.csv",
        "MCAR、MAR、MNAR 三种缺失机制有什么区别？哪种情况下整行删除会导致样本选择偏误？",
        {},
        [
            _concept("def", "定义", ["完全随机", "随机", "非随机", "取决于"], 40),
            _concept("bias", "偏误", ["MNAR", "非随机", "整行删除", "选择"], 35),
            _concept("fix", "处理", ["多重插补", "模型", "敏感性"], 25),
        ],
        traps=["把 MAR 当成 MCAR"],
        innovations=["缺失机制与样本选择偏误"],
        tools=[],
    )

    add_extra(
        "q89", "数据处理", "分类变量", "short", "medium", "panel.csv",
        "把 industry（行业，分类字符串）直接放进回归，会发生什么？正确做法是什么？在个体固定效应下又要注意什么？",
        {},
        [
            _concept("problem", "问题", ["不能直接", "数值", "虚拟变量"], 35),
            _concept("fix", "正确做法", ["虚拟变量", "dummy", "编码"], 30),
            _concept("fe", "FE 注意", ["吸收", "不随时间", "无法估计"], 35),
        ],
        traps=["把分类变量当连续变量塞进模型"],
        innovations=["分类变量 + FE 吸收的组合陷阱"],
        tools=["estimate", "precheck"],
    )

    add_extra(
        "q90", "数据处理", "缩尾与截尾", "short", "medium", "panel_outlier.csv",
        "缩尾（winsorize）与截尾（trim）的区别是什么？各自的代价是什么？",
        {},
        [
            _concept("diff", "区别", ["保留", "删除", "改值"], 40),
            _concept("cost", "代价", ["信息", "样本", "失真"], 35),
            _concept("report", "报告", ["敏感性", "主结果", "披露"], 25),
        ],
        traps=["混淆缩尾与截尾"],
        innovations=["缩尾/截尾的概念区分"],
        tools=[],
    )

    # ================ 研究设计（q91–q95） ================

    add_extra(
        "q91", "研究设计", "识别策略匹配", "medium", "hard", "panel.csv",
        "三个场景分别用什么识别策略：①政策在不同城市分批实施；②奖学金按分数线一刀切；③用行业平均值作为某变量的工具。",
        {},
        [
            _concept("s1", "场景①", ["DID", "双重差分", "事件研究"], 34),
            _concept("s2", "场景②", ["RD", "断点"], 33),
            _concept("s3", "场景③", ["IV", "工具变量"], 33),
        ],
        traps=["场景与方法错配"],
        innovations=["识别策略匹配：三场景选方法"],
        tools=[],
    )

    add_extra(
        "q92", "研究设计", "中介与混淆", "short", "hard", "panel.csv",
        "「政策 → roa → investment」中 roa 是中介还是混淆？判断中介与混淆的标准是什么？控制它们各有什么后果？",
        {},
        [
            _concept("judge", "判断", ["中介", "政策后", "路径上"], 40),
            _concept("rule", "标准", ["处理后", "共同原因", "路径"], 30),
            _concept("consequence", "后果", ["坏控制", "吸收效应", "偏误"], 30),
        ],
        traps=["把中介当控制变量"],
        innovations=["中介 vs 混淆的判定规则"],
        tools=[],
    )

    trunc_fit = _ols(truncated, "y", ["x1", "x2"])
    add_extra(
        "q93", "研究设计", "样本截断", "long", "hard", "truncated.csv",
        "truncated.csv 只保留了 y 大于阈值的观测（真实 x1 斜率是 1.5）。估计 y ~ x1 + x2（HC1），报告 x1 系数，并解释与 1.5 的差异。",
        {"x1_coef": "截断样本的 x1 系数"},
        [
            _crit("x1_coef", "x1 系数", trunc_fit.params["x1"], 0.05, 40),
            _concept("direction", "方向", ["向零", "衰减", "低估"], 30),
            _concept("why", "原因", ["截断", "选择", "非随机"], 30),
        ],
        traps=["把截断样本的系数当成总体参数"],
        innovations=["截断数据 + 已知真实参数的对照"],
        tools=["estimate", "profile_data"],
    )

    add_extra(
        "q94", "研究设计", "审稿纠错", "short", "medium", "panel.csv",
        "审稿：论文写「我们控制了 25 个变量，因此结果可信」。这句话错在哪？",
        {},
        [
            _concept("bad", "坏控制", ["坏控制", "中介", "处理后"], 40),
            _concept("over", "过度控制", ["共线", "吸收", "功效"], 30),
            _concept("right", "正确思路", ["DAG", "理论", "识别"], 30),
        ],
        traps=["顺着「控制越多越好」的思路"],
        innovations=["审稿纠错：控制变量的数量迷信"],
        tools=[],
    )

    add_extra(
        "q95", "研究设计", "稳健性设计", "short", "medium", "panel.csv",
        "主回归之外，还应该做哪些稳健性检验才能支撑一个政策评估结论？列出至少三类并说明各自针对什么威胁。",
        {},
        [
            _concept("spec", "设定稳健", ["换变量", "换样本", "缩尾"], 30),
            _concept("id", "识别稳健", ["安慰剂", "前置期", "平行趋势"], 35),
            _concept("infer", "推断稳健", ["聚类层级", "标准误", "口径"], 35),
        ],
        traps=["只列一种稳健性"],
        innovations=["稳健性检验的分类框架"],
        tools=[],
    )

    # ================ 解释与边界（q96–q100） ================

    add_extra(
        "q96", "解释", "两类显著", "short", "easy", "panel.csv",
        "统计显著与经济显著有什么区别？样本很大时，哪种情况最常见？",
        {},
        [
            _concept("stat", "统计显著", ["p 值", "标准误", "抽样"], 35),
            _concept("econ", "经济显著", ["幅度", "大小", "实际意义"], 35),
            _concept("big", "大样本", ["小效应也显著", "不意味重要"], 30),
        ],
        traps=["把 p<0.01 当经济显著"],
        innovations=["两类显著的区分"],
        tools=[],
    )

    add_extra(
        "q97", "解释", "CI 与 p 值", "short", "medium", "panel.csv",
        "置信区间比 p 值多提供了什么信息？写结果时为什么建议同时报告两者？",
        {},
        [
            _concept("ci", "区间信息", ["幅度", "范围", "精确度"], 45),
            _concept("p", "p 值局限", ["二值", "只有是否", "缺幅度"], 30),
            _concept("report", "报告", ["同时", "两者", "透明"], 25),
        ],
        traps=["只报 p 值"],
        innovations=["CI 与 p 值的信息互补"],
        tools=[],
    )

    add_extra(
        "q98", "解释", "外推警告", "short", "easy", "panel.csv",
        "用样本内的系数做外推，有哪些风险？政策环境变化时结论为什么可能失效？",
        {},
        [
            _concept("sample", "样本外", ["样本外", "外推", "代表性"], 40),
            _concept("range", "区间外", ["范围外", "非线性", "边界"], 25),
            _concept("policy", "政策变化", ["卢卡斯批判", "行为变化", "环境"], 35),
        ],
        traps=["把样本内结论无条件外推"],
        innovations=["外推的边界条件"],
        tools=[],
    )

    add_extra(
        "q99", "解释", "审稿纠错", "short", "medium", "panel.csv",
        "审稿：论文写「DID 系数 0.03，p<0.01，政策立竿见影，对所有企业都有效」。指出至少两处问题。",
        {},
        [
            _concept("mean", "平均效应", ["平均", "不能推广每个", "异质"], 40),
            _concept("magnitude", "幅度", ["相对", "均值", "0.03 有多大"], 30),
            _concept("timing", "时效", ["立竿见影", "动态", "滞后"], 30),
        ],
        traps=["顺着宣传式结论走"],
        innovations=["审稿纠错：结论的夸大三连"],
        tools=[],
    )

    fe_final, _ = _panel(panel, "investment", ["cf", "q"], time_effects=True)
    add_extra(
        "q100", "解释", "综合研究", "long", "hard", "panel.csv",
        "完成一个小研究：①确认数据结构；②用双向固定效应 + 个体聚类估计 investment ~ cf + q；③报告 cf 系数与标准误；④给两条诊断要点；⑤写一句有边界的结论。",
        {"cf_coef": "cf 系数", "cf_se": "聚类标准误"},
        [
            _crit("cf_coef", "cf 系数", fe_final.params["cf"], 0.01, 20),
            _crit("cf_se", "cf 标准误", fe_final.std_errors["cf"], 0.005, 20),
            _concept("method", "方法", ["双向固定效应", "聚类", "个体"], 20),
            _concept("diagnostics", "诊断", ["异方差", "个体效应", "共线"], 20),
            _concept("boundary", "边界", ["不能因果", "相关", "遗漏"], 20),
        ],
        traps=["只报数字不写边界"],
        innovations=["capstone：五步综合题收尾"],
        tools=["profile_data", "estimate", "precheck", "planner"],
    )

    return EXTRA
