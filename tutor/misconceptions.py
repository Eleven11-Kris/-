"""误解分类学。

这是整个教学产品的护城河：计量教学里真正难改的不是计算，而是概念性误解。
每条误解都绑定：触发信号 → 学生实际相信什么 → 为什么错 → 追问话术 → 纠正要点。

设计原则：只做「诊断 + 追问」，不直接给答案。
教学有效性来自让学生自己发现矛盾，而不是被纠正。
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Misconception:
    key: str
    title: str
    topic: str
    severity: str
    patterns: tuple[str, ...]
    belief: str
    why_wrong: str
    probe: str
    fix: str


MISCONCEPTIONS: tuple[Misconception, ...] = (
    Misconception(
        key="r2_goodness",
        title="把 R² 当成模型好坏的判据",
        topic="r2",
        severity="core",
        patterns=(
            r"r\s*[²2].{0,10}(高|大).{0,14}(所以|说明|证明|意味着|就).{0,12}(模型|回归|结论).{0,8}(好|对|可靠|成立|没问题|准)",
            r"(拟合|解释力).{0,8}(好|高).{0,14}(所以|说明).{0,10}(模型|结论).{0,8}(可靠|对|成立|没问题)",
            r"r\s*[²2].{0,8}(低|小).{0,12}(所以|说明).{0,8}(模型|回归).{0,8}(没用|不好|不行|没意义)",
        ),
        belief="R² 越高模型越好，R² 低就说明模型没用。",
        why_wrong=(
            "R² 只描述样本内拟合程度。加变量它必然上升，所以它奖励复杂度；"
            "它完全不检验外生性、不检验识别策略，也不告诉你系数是不是因果效应。"
            "金融收益率回归的 R² 常常只有 0.01 到 0.05，但系数依然有意义。"
        ),
        probe="如果一个模型 R² 高达 0.98，但你把因变量的滞后项放进了右边，它的 R² 还能说明什么？",
        fix="看 R² 之前先问：这个模型想回答什么问题？解释性研究看系数和识别，预测性研究看样本外误差。",
    ),
    Misconception(
        key="pvalue_effect",
        title="把 p 值当成效应大小",
        topic="pvalue",
        severity="core",
        patterns=(
            r"p\s*值.{0,10}(小|低|小于).{0,14}(说明|意味着|代表|所以).{0,12}(效应|影响|作用|效果).{0,6}(大|强|明显)",
            r"显著.{0,10}(所以|说明|意味着).{0,10}(效应|影响|作用).{0,6}(很|比较)?(大|强)",
        ),
        belief="p 值越小，说明效应越大、越重要。",
        why_wrong=(
            "p 值混合了效应大小和样本量。样本足够大时，经济上微不足道的效应也会得到极小的 p 值；"
            "样本小时，真实的强效应也可能不显著。显著性回答的是「有没有证据」，不是「有多重要」。"
        ),
        probe="同一个真实效应，把样本量从 500 扩到 50000，p 值会怎么变？那效应本身变大了吗？",
        fix="效应大小看系数和置信区间，重要性看经济含义（一个标准差的变化带来多少变化）。",
    ),
    Misconception(
        key="pvalue_null",
        title="不显著就等于没有效应",
        topic="pvalue",
        severity="common",
        patterns=(
            r"(不显著|没显著|未显著).{0,14}(所以|说明|意味着|就是).{0,12}(没有|没|不存在|不|无).{0,8}(效应|影响|关系)",
        ),
        belief="p 值大于 0.05 就证明效应为零。",
        why_wrong=(
            "不显著只说明「证据不足以拒绝零」，可能是效应真的小，也可能只是样本不够、噪声太大。"
            "置信区间很宽时，它同时兼容「很大的正效应」和「很大的负效应」。"
        ),
        probe="一个系数是 0.8，标准误是 0.5，p 值 0.11。你能说真实效应一定接近 0 吗？",
        fix="看置信区间：它给出的是与数据相容的效应范围，比「显著/不显著」信息量大得多。",
    ),
    Misconception(
        key="fe_endogeneity",
        title="以为固定效应解决了内生性",
        topic="fe",
        severity="core",
        patterns=(
            r"(固定效应|fe|双向固定效应).{0,16}(解决|消除|处理|搞定).{0,14}(内生性|内生|遗漏变量)",
            r"(加了|用了|做了|上了).{0,10}固定效应.{0,12}(就|所以).{0,12}(没有|不存在|不用管|不用担心).{0,8}(内生|遗漏)",
        ),
        belief="只要加了固定效应，内生性问题就解决了。",
        why_wrong=(
            "固定效应只吸收「不随时间变化」的个体特征。"
            "如果有个随时间变化的冲击同时影响 x 和 y（政策、行情、管理层更换），FE 完全无能为力，"
            "甚至可能放大偏误，因为它把有用的跨个体变异也消掉了。"
        ),
        probe="假设某年出台了行业补贴，既提高了企业杠杆又提高了盈利。这个冲击会被个体固定效应吸收吗？",
        fix="判断内生性要先问「混淆因素随时间变不变」。变的要靠控制变量、IV、DID 或事件研究。",
    ),
    Misconception(
        key="cluster_fix",
        title="以为聚类标准误能修一切",
        topic="se",
        severity="common",
        patterns=(
            r"聚类.{0,14}(标准误)?.{0,12}(解决|修正|处理|搞定).{0,14}(所有|一切|全部|内生|偏误)",
            r"(稳健标准误|聚类标准误).{0,12}(就|可以).{0,10}(没问题|放心|解决|对了)",
        ),
        belief="用了聚类标准误，模型就可靠了。",
        why_wrong=(
            "聚类标准误只修正「不确定性估计」，让 t 值和置信区间更诚实；"
            "它对系数的点估计毫无影响。系数有偏时，聚类只会让你更精确地错。"
        ),
        probe="聚类标准误改变的是系数估计值，还是系数的标准误？",
        fix="两件事分开处理：点估计的偏误靠识别策略（FE / IV / DID），不确定性靠标准误设定。",
    ),
    Misconception(
        key="control_causal",
        title="以为控制了变量就是因果",
        topic="endogeneity",
        severity="core",
        patterns=(
            r"(控制|加入|放入|加了).{0,12}(控制变量|其他变量|若干变量).{0,12}(就|所以|说明|即可).{0,10}(因果|因果关系)",
            r"控制了.{0,14}(所以|说明|证明).{0,10}(因果|影响|作用)",
        ),
        belief="把可能的混淆因素都放进回归，系数就可以解释为因果效应。",
        why_wrong=(
            "控制变量只在你控制对了的时候有用。三类坏控制会制造偏误："
            "中介变量（x 影响它、它影响 y）、对撞变量（x 和 y 都影响它）、以及被处理影响的变量。"
            "而且不可观测的混淆因素根本控制不了。"
        ),
        probe="如果 CEO 能力同时影响融资决策和公司业绩，你在回归里放一个「管理层持股」能控制住它吗？",
        fix="因果识别靠设计（随机化、外生冲击、工具变量），不靠往右边堆变量。",
    ),
    Misconception(
        key="level_regression",
        title="直接对价格水平做回归",
        topic="unitroot",
        severity="common",
        patterns=(
            r"(直接|拿来|就用|直接用).{0,10}(价格|指数|股价|水平值|收盘价|市值).{0,10}(做|跑|回归)",
            r"(价格|指数|股价|水平值).{0,12}(直接|拿来|就用).{0,10}(做|跑|回归)",
            r"(价格|指数|股价).{0,8}对.{0,8}(价格|指数|股价).{0,8}回归",
        ),
        belief="价格序列可以直接进回归，系数显著就说明有关系。",
        why_wrong=(
            "价格和指数通常带单位根。两条各自随机游走的序列做回归，"
            "会以很高概率得到「显著」的系数，这是伪回归。"
        ),
        probe="让两只毫无关系的股票价格各自随机游走 1000 期，再互相回归，你觉得 t 值会是多少？",
        fix="先做单位根检验。差分后平稳才做常规推断；若检验出协整，用误差修正模型。",
    ),
    Misconception(
        key="multicollinearity_drop",
        title="一看到共线性就删变量",
        topic="multicollinearity",
        severity="common",
        patterns=(
            r"(共线性|多重共线|vif).{0,14}(要|应该|必须|就).{0,10}(删|去掉|剔除|删除).{0,8}(变量|一个|掉)",
        ),
        belief="VIF 高就必须删掉一个变量。",
        why_wrong=(
            "共线性放大的是系数方差，不引入偏误。删掉一个相关变量，"
            "如果它本身是混淆因素，反而制造遗漏变量偏误，用「更小的标准误」换来「错误的系数」。"
            "很多时候正确做法是保留、扩大样本、或承认精度有限。"
        ),
        probe="共线性影响的是系数的期望，还是系数的方差？删变量后哪一个会变差？",
        fix="先判断共线性来自哪里：真共线、还是交互项/多项式造成的伪共线。后者应中心化而不是删。",
    ),
    Misconception(
        key="hetero_biased",
        title="以为异方差会让系数有偏",
        topic="hetero",
        severity="common",
        patterns=(
            r"异方差.{0,14}(导致|使得|会让|造成|引起|所以|就|会).{0,12}(系数|估计|beta|β|回归结果).{0,10}(有偏|不一致|错|偏)",
        ),
        belief="存在异方差，系数估计就是错的。",
        why_wrong=(
            "异方差破坏的是有效性（标准误、t 值、置信区间），OLS 系数本身仍然无偏且一致。"
            "混淆这两者会导致错误补救：有人因此换模型、改样本，反而引入了真正的偏误。"
        ),
        probe="异方差是误差的方差随 x 变化。它会影响 E[β̂|X] 吗？",
        fix="异方差只需要换稳健标准误（HC1/HC3），系数点估计不用动。",
    ),
    Misconception(
        key="dropna_ok",
        title="缺失值直接删掉就行",
        topic="panel",
        severity="common",
        patterns=(
            r"(缺失值|缺失|nan).{0,12}(直接|统统|全部|一律).{0,8}(删|去掉|剔除|drop)",
            r"(删掉|剔除|drop).{0,8}(缺失).{0,8}(就|可以).{0,6}(了|没问题)",
        ),
        belief="有缺失就整行删掉，反正样本还够。",
        why_wrong=(
            "整行删除只有在缺失完全随机时才不产生偏误。"
            "如果业绩差的公司更不愿意披露，删掉缺失样本等于系统性剔除了差公司，"
            "估计出来的关系会被压缩或反向。"
        ),
        probe="如果披露意愿和公司业绩相关，删掉缺失样本后，剩下的样本是什么样子？",
        fix="先看缺失率和缺失模式；必要时做敏感性分析，或使用多重插补。",
    ),
    Misconception(
        key="more_controls_better",
        title="控制变量越多越好",
        topic="endogeneity",
        severity="common",
        patterns=(
            r"控制变量.{0,12}(越多|尽量多|尽可能多|多加|多放).{0,10}(越|更)?(好|准|可靠)",
        ),
        belief="把能想到的变量都控制上，结果就更可信。",
        why_wrong=(
            "控制变量不是免费的。坏控制（中介、对撞、被处理影响的变量）会引入新的偏误，"
            "还可能吸收掉你想估计的那部分变异。自由度损失也会让标准误变大。"
        ),
        probe="如果你控制了一个「x 影响它、它影响 y」的中介变量，x 的系数会变成什么？",
        fix="控制变量要有理论依据：它是混淆因素才放，是中介或结果就不该放。",
    ),
    Misconception(
        key="p_hacking",
        title="不显著就换设定",
        topic="pvalue",
        severity="core",
        patterns=(
            r"(不显著|没显著).{0,14}(就|那|可以).{0,10}(换|调整|改|删|试).{0,10}(模型|样本|变量|设定|控制)",
            r"(试|调|换).{0,12}(到|出|成).{0,8}显著",
        ),
        belief="结果不显著，换个模型或样本再试，直到显著为止。",
        why_wrong=(
            "这是在数据里找噪声。如果试了 20 种设定，即使真实效应为零，"
            "平均也会有一个「显著」的结果（多重比较问题）。"
            "更严重的是，报告出来的显著性已经不再有名义上的含义。"
        ),
        probe="如果你试了 20 种设定，只有 1 种 p<0.05，这个 0.05 还意味着什么？",
        fix="设定应该在看到结果之前定下来。稳健性检验是「验证」，不是「筛选」。",
    ),
    Misconception(
        key="correlation_causal",
        title="把相关直接当因果",
        topic="endogeneity",
        severity="core",
        patterns=(
            r"(相关).{0,10}(就|说明|等于|意味着).{0,8}(因果|导致|引起)",
        ),
        belief="两个变量显著相关，就说明一个是另一个的原因。",
        why_wrong=(
            "相关可以由三种结构产生：x 影响 y、y 影响 x、以及第三个变量同时影响两者。"
            "回归系数只描述条件相关，除非有识别策略，否则不能赋予因果解释。"
        ),
        probe="冰淇淋销量和溺水人数高度相关。是冰淇淋导致溺水吗？还有什么可能的解释？",
        fix="要谈因果，必须先说清楚：反事实是什么，识别假设是什么，它凭什么成立。",
    ),
)

_BY_KEY = {m.key: m for m in MISCONCEPTIONS}
_COMPILED = [(m, [re.compile(p, re.IGNORECASE) for p in m.patterns]) for m in MISCONCEPTIONS]


def detect(text: str, limit: int = 3) -> list[dict]:
    """在学生表述里找误解信号。只返回命中，不做推断。"""
    hits: list[dict] = []
    for m, patterns in _COMPILED:
        for pat in patterns:
            found = pat.search(text)
            if found:
                hits.append(
                    {
                        "key": m.key,
                        "title": m.title,
                        "topic": m.topic,
                        "severity": m.severity,
                        "belief": m.belief,
                        "why_wrong": m.why_wrong,
                        "probe": m.probe,
                        "fix": m.fix,
                        "matched": found.group(0),
                    }
                )
                break
    order = {"core": 0, "common": 1}
    hits.sort(key=lambda h: order.get(h["severity"], 2))
    return hits[:limit]


def by_key(key: str) -> Misconception | None:
    return _BY_KEY.get(key)


def catalog() -> list[dict]:
    return [
        {"key": m.key, "title": m.title, "topic": m.topic, "severity": m.severity, "belief": m.belief}
        for m in MISCONCEPTIONS
    ]
