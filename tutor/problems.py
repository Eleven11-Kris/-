"""练习题题库：按四个能力维度组织。

维度划分（对应评审意见里的四维能力画像）：
  conceptual    概念理解 —— 这个量在说什么
  mathematical  数学理解 —— 公式与推导能不能算对
  application   模型应用 —— 拿到数据该选哪个模型
  judgment      研究判断 —— 结论能不能这么说

判分原则：
  choice  精确匹配
  numeric 数值容差
  short   按要点命中率给分，**不给"对/错"的二元结论**——
          简答题的关键词匹配只能说明"覆盖了几个要点"，
          不能假装能判断论证质量。

每道题都绑定一个常见误解（misconception），答错时直接指出是哪一类错误，
而不是笼统地说"再想想"。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Dimension = Literal["conceptual", "mathematical", "application", "judgment"]

DIMENSIONS: tuple[str, ...] = ("conceptual", "mathematical", "application", "judgment")

DIMENSION_LABEL = {
    "conceptual": "概念理解",
    "mathematical": "数学理解",
    "application": "模型应用",
    "judgment": "研究判断",
}

DIMENSION_HINT = {
    "conceptual": "这个量到底在说什么",
    "mathematical": "公式与推导能不能算对",
    "application": "拿到数据该选哪个模型",
    "judgment": "结论能不能这么说",
}


@dataclass
class RubricPoint:
    text: str
    keywords: tuple[str, ...]


@dataclass
class Problem:
    id: str
    concept: str
    dimension: str
    kind: str                 # choice | numeric | short
    difficulty: int           # 1 基础 / 2 进阶 / 3 综合
    stem: str
    options: tuple[str, ...] = ()
    answer: str = ""          # choice: "A"；numeric: 数值字符串
    tolerance: float = 0.0
    rubric: tuple[RubricPoint, ...] = ()
    explanation: str = ""
    misconception: str = ""
    tags: tuple[str, ...] = field(default_factory=tuple)


def _c(**kw) -> Problem:
    return Problem(**kw)


PROBLEMS: list[Problem] = [
    # ---------------------------------------------------------------- 固定效应
    _c(
        id="fe-c1", concept="fe", dimension="conceptual", kind="choice", difficulty=2,
        stem="在企业固定效应模型里，为什么「企业规模」（样本期内不变）的系数估不出来？",
        options=(
            "A. 样本量不够，需要更多企业",
            "B. 组内去均值后这个变量恒等于 0，没有变异可供识别",
            "C. 它和因变量不相关，所以被剔除",
            "D. 标准误无法计算，系统自动跳过",
        ),
        answer="B",
        explanation="固定效应把每个观测减去该企业的均值。不随时间变化的变量减去自己的均值后恒为 0，"
        "回归无法识别它的系数。这不是数据缺陷，而是模型的定义使然。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="fe-m1", concept="fe", dimension="mathematical", kind="numeric", difficulty=1,
        stem="某企业三年的杠杆率为 0.4、0.5、0.6。做个体固定效应（组内去均值）后，第一年的取值是多少？",
        answer="-0.1", tolerance=0.001,
        explanation="均值 = (0.4+0.5+0.6)/3 = 0.5，第一年 0.4 − 0.5 = −0.1。",
    ),
    _c(
        id="fe-a1", concept="fe", dimension="application", kind="choice", difficulty=2,
        stem="你有 60 家企业 8 年的面板，想估计「董事会规模」对 ROA 的影响，但董事会规模在样本期内几乎不变。最合适的做法是？",
        options=(
            "A. 直接跑固定效应，等系统报错再说",
            "B. 改用随机效应并做 Mundlak 检验，或在文中说明该变量只能靠组间变异识别",
            "C. 去掉固定效应直接跑 OLS，反正系数都能出来",
            "D. 把董事会规模取对数后再放进固定效应",
        ),
        answer="B",
        explanation="取对数不改变「不随时间变化」这个事实，A 和 D 都行不通。C 会把个体异质性全部塞进误差项，"
        "造成遗漏变量偏误。B 承认了这个变量的识别来源只有组间变异，是诚实的做法。",
    ),
    _c(
        id="fe-j1", concept="fe", dimension="judgment", kind="short", difficulty=3,
        stem="某研究写道：「固定效应模型下 X 显著，因此 X 对 Y 有因果影响。」请指出这个推理至少两个问题。",
        rubric=(
            RubricPoint("固定效应只排除不随时间变化的遗漏变量，时变遗漏变量仍在", ("时变", "不随时间", "遗漏", "随时间变化")),
            RubricPoint("仍可能存在反向因果或联立性", ("反向因果", "互为因果", "联立", "同时决定")),
            RubricPoint("因果结论需要明确的识别策略（外生冲击、工具变量、政策断点等）", ("识别", "外生", "工具变量", "冲击", "断点", "DID", "双重差分")),
        ),
        explanation="固定效应解决的是「个体异质性」这一类内生性，不是全部内生性。"
        "要让「显著」变成「因果」，必须说清楚变异来自哪里、为什么外生。",
        misconception="fe_endogeneity",
    ),
    # ---------------------------------------------------------------- 内生性
    _c(
        id="end-c1", concept="endogeneity", dimension="conceptual", kind="choice", difficulty=2,
        stem="内生性（解释变量与误差项相关）的典型来源是哪一组？",
        options=(
            "A. 异方差、自相关、多重共线性",
            "B. 遗漏变量、反向因果、测量误差",
            "C. 样本量不足、异常值、函数形式错误",
            "D. 单位根、协整、结构突变",
        ),
        answer="B",
        explanation="A 影响的是标准误（推断），C 影响估计的稳定性，D 是时间序列问题。"
        "只有 B 会让解释变量与误差项相关，从而使系数本身有偏。",
        misconception="hetero_biased",
    ),
    _c(
        id="end-m1", concept="endogeneity", dimension="mathematical", kind="numeric", difficulty=2,
        stem="真实模型为 y = βx + u，遗漏了 u。已知 Var(x) = 4，Cov(x, u) = 2。那么 OLS 估计量的概率极限等于 β 加上多少？",
        answer="0.5", tolerance=0.001,
        explanation="遗漏变量偏误 = Cov(x,u)/Var(x) = 2/4 = 0.5，方向为正，即 OLS 高估 β。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="end-a1", concept="endogeneity", dimension="application", kind="choice", difficulty=2,
        stem="研究教育对收入的回报，但「个人能力」不可观测，且能力与受教育年限正相关。直接做 OLS 会怎样？",
        options=(
            "A. 低估教育回报率",
            "B. 高估教育回报率",
            "C. 系数无偏，只是标准误偏大",
            "D. 无法判断方向",
        ),
        answer="B",
        explanation="能力既提高收入又与教育正相关，属于正向遗漏变量偏误，OLS 会把能力的作用算到教育头上。",
    ),
    _c(
        id="end-j1", concept="endogeneity", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「只要多加控制变量就能解决内生性。」请评价这个说法。",
        rubric=(
            RubricPoint("只能控制可观测的变量，不可观测的遗漏变量仍在", ("可观测", "观测到", "不可观测", "观察不到", "遗漏")),
            RubricPoint("加入「坏控制」（中介变量、结果变量）反而引入新偏误", ("坏控制", "中介", "结果变量", "过度控制", "bad control")),
            RubricPoint("真正需要的是识别策略，而不是变量数量", ("识别", "外生", "工具变量", "冲击", "断点")),
        ),
        explanation="控制变量只能处理「已知且可观测」的混杂。把它当成万能药，会带来过度控制偏误——"
        "控制住中介变量会把真实效应也一并抹掉。",
        misconception="more_controls_better",
    ),
    # ---------------------------------------------------------------- 异方差
    _c(
        id="het-c1", concept="hetero", dimension="conceptual", kind="choice", difficulty=2,
        stem="存在异方差时，OLS 的系数估计和标准误分别会怎样？",
        options=(
            "A. 系数有偏，标准误正确",
            "B. 系数无偏，标准误有偏",
            "C. 两者都有偏",
            "D. 两者都正确，只是 R² 变低",
        ),
        answer="B",
        explanation="异方差违反的是同方差假设，不影响误差项与解释变量的正交性，所以系数仍然无偏；"
        "但它会让标准误的公式失效，t 检验不可靠。",
        misconception="hetero_biased",
    ),
    _c(
        id="het-m1", concept="hetero", dimension="mathematical", kind="numeric", difficulty=2,
        stem="Breusch-Pagan 检验统计量为 nR²。若样本量 n = 200，辅助回归的 R² = 0.05，统计量是多少？",
        answer="10", tolerance=0.01,
        explanation="BP = nR² = 200 × 0.05 = 10。在 2 个自由度下，5% 临界值约 5.99，因此拒绝同方差。",
    ),
    _c(
        id="het-a1", concept="hetero", dimension="application", kind="choice", difficulty=2,
        stem="你用 500 家上市公司的横截面数据回归，残差的离散程度随公司规模明显增大。应当优先怎么处理？",
        options=(
            "A. 删掉大公司，让样本更整齐",
            "B. 使用异方差稳健标准误，并在文中说明",
            "C. 改用固定效应模型",
            "D. 把因变量取对数就一定解决",
        ),
        answer="B",
        explanation="删样本会破坏代表性，取对数只能缓解不一定消除，横截面数据也没有固定效应可用。"
        "稳健标准误是最小代价的正确做法。",
        misconception="hetero_biased",
    ),
    _c(
        id="het-j1", concept="hetero", dimension="judgment", kind="short", difficulty=3,
        stem="有人说：「用了稳健标准误，异方差问题就解决了。」这句话哪里不准确？",
        rubric=(
            RubricPoint("稳健标准误只修正推断（标准误/t 值），不改变系数估计", ("标准误", "推断", "t 值", "显著性", "不改变系数")),
            RubricPoint("它不提高估计效率，加权最小二乘（WLS/FGLS）才可能更有效", ("效率", "加权", "WLS", "FGLS", "有效")),
            RubricPoint("异方差也可能提示模型设定问题（如遗漏变量、非线性）", ("设定", "遗漏", "非线性", "函数形式")),
        ),
        explanation="稳健标准误是「把推断修正到可信」，不是「把模型变对」。"
        "异方差有时是模型漏掉了变量或函数形式不对的信号。",
    ),
    # ---------------------------------------------------------------- p 值
    _c(
        id="p-c1", concept="pvalue", dimension="conceptual", kind="choice", difficulty=2,
        stem="p = 0.04 的正确解释是？",
        options=(
            "A. 原假设为真的概率是 4%",
            "B. 在原假设成立的前提下，出现当前或更极端结果的概率是 4%",
            "C. 效应量有 96% 的可能是真实的",
            "D. 有 4% 的概率是研究出错",
        ),
        answer="B",
        explanation="p 值是「假设 H0 为真时数据的极端程度」，不是 H0 为真的概率，也不含效应大小。"
        "把 p 值当成「结论为真的概率」是最常见的误读。",
        misconception="pvalue_null",
    ),
    _c(
        id="p-m1", concept="pvalue", dimension="mathematical", kind="numeric", difficulty=1,
        stem="某系数估计为 0.5，标准误为 0.25。t 值是多少？",
        answer="2", tolerance=0.01,
        explanation="t = 0.5 / 0.25 = 2。t 值 = 系数 ÷ 标准误，衡量「估计值离 0 有几个标准误」。"
        "自由度较大时 |t| > 1.96 对应 5% 双侧显著，所以 2 刚好过线。",
    ),
    _c(
        id="p-a1", concept="pvalue", dimension="application", kind="choice", difficulty=2,
        stem="同一个系数、同一个模型，把样本量从 100 增加到 10000（系数几乎不变），p 值会怎么变？",
        options=(
            "A. 基本不变，因为系数没变",
            "B. 变小，因为标准误随样本量下降",
            "C. 变大，因为数据更嘈杂",
            "D. 无法判断",
        ),
        answer="B",
        explanation="p 值同时取决于效应大小和精度。样本量上去后标准误变小，同样的系数会变得更「显著」——"
        "这正是「统计显著不等于重要」的原因。",
        misconception="pvalue_effect",
    ),
    _c(
        id="p-j1", concept="pvalue", dimension="judgment", kind="short", difficulty=3,
        stem="两位研究者报告同一关系的估计：一位 p = 0.04，另一位 p = 0.06。有人据此认为前者的效应更大。请评价。",
        rubric=(
            RubricPoint("p 值不反映效应大小，只反映「在 H0 下有多极端」", ("效应大小", "不含效应", "不反映", "效应量")),
            RubricPoint("p 值受样本量和标准误影响，两组结果的差异可能来自精度", ("样本量", "标准误", "精度", "标准误大小")),
            RubricPoint("应比较点估计与置信区间，而不是比较 p 值", ("置信区间", "点估计", "区间估计")),
        ),
        explanation="p 值是可比较「显著性」的指标，但不是可比较「效应」的指标。"
        "跨研究比较效应要看点估计和置信区间。",
        misconception="pvalue_effect",
    ),
    # ---------------------------------------------------------------- R²
    _c(
        id="r2-c1", concept="r2", dimension="conceptual", kind="choice", difficulty=1,
        stem="R² = 0.9 意味着什么？",
        options=(
            "A. 模型有 90% 的概率是正确的",
            "B. 因变量 90% 的样本内变异被模型解释了",
            "C. 90% 的系数是显著的",
            "D. 预测误差是 10%",
        ),
        answer="B",
        explanation="R² 只描述样本内的拟合程度。它不涉及因果、不涉及假设是否成立，也不能当「模型正确率」。",
        misconception="r2_goodness",
    ),
    _c(
        id="r2-a1", concept="r2", dimension="application", kind="choice", difficulty=1,
        stem="在同一个因变量下，往模型里加入一个与 y 完全无关的解释变量，R² 会？",
        options=("A. 下降", "B. 不变", "C. 不会下降（通常略升）", "D. 变成负数"),
        answer="C",
        explanation="R² 是残差平方和的单调函数，多加变量只会让拟合变好或不变。"
        "所以比较模型要看调整 R² 或信息准则。",
        misconception="r2_goodness",
    ),
    _c(
        id="r2-j1", concept="r2", dimension="judgment", kind="short", difficulty=2,
        stem="有同学按 R² 高低来选模型，认为 R² 越高模型越好。请指出问题。",
        rubric=(
            RubricPoint("R² 随变量增加单调不降，会奖励过度拟合", ("过拟合", "单调", "加变量", "变量越多")),
            RubricPoint("应看调整 R² 或 AIC/BIC 等信息准则", ("调整", "AIC", "BIC", "信息准则")),
            RubricPoint("R² 与因果识别无关，高 R² 不代表结论可信", ("因果", "识别", "内生", "无关")),
        ),
        explanation="R² 衡量的是拟合，不是正确性。选模型要同时看解释力、简洁性和识别策略。",
        misconception="r2_goodness",
    ),
    # ---------------------------------------------------------------- OLS 与标准误
    _c(
        id="ols-c1", concept="ols", dimension="conceptual", kind="choice", difficulty=1,
        stem="普通最小二乘（OLS）最小化的是什么？",
        options=("A. 残差绝对值之和", "B. 残差平方和", "C. 残差的标准差", "D. R² 的补数"),
        answer="B",
        explanation="最小化残差平方和，因此对极端值敏感——一个很大的残差会被平方放大。",
    ),
    _c(
        id="ols-m1", concept="ols", dimension="mathematical", kind="numeric", difficulty=1,
        stem="简单回归 y = a + bx 中，x 的均值是 3，y 的均值是 5，斜率 b = 2。截距 a 是多少？",
        answer="-1", tolerance=0.001,
        explanation="回归直线过均值点：5 = a + 2×3，所以 a = −1。",
    ),
    _c(
        id="se-c1", concept="se", dimension="conceptual", kind="choice", difficulty=2,
        stem="系数标准误衡量的是什么？",
        options=(
            "A. 系数估计值的误差大小",
            "B. 若重复抽样无数次，系数估计值围绕真值的离散程度",
            "C. 样本中因变量的波动",
            "D. 模型残差的标准差",
        ),
        answer="B",
        explanation="标准误是估计量的抽样分布的标准差，衡量的是「换一批样本，估计会飘多少」。"
        "它不是单个样本内的误差。",
    ),
    _c(
        id="se-a1", concept="se", dimension="application", kind="choice", difficulty=2,
        stem="60 家企业、8 年的面板数据，同一个企业不同年份的误差很可能相关。应该优先用哪种标准误？",
        options=(
            "A. 常规标准误",
            "B. 异方差稳健标准误（HC1）",
            "C. 按企业聚类的标准误",
            "D. 不用标准误，只看系数",
        ),
        answer="C",
        explanation="聚类标准误按「误差相关的最小层级」聚类。同一企业跨年相关，就按企业聚类；"
        "HC1 只处理异方差，不处理组内相关。",
        misconception="cluster_fix",
    ),
    # ---------------------------------------------------------------- 共线性与面板
    _c(
        id="mc-c1", concept="multicollinearity", dimension="conceptual", kind="choice", difficulty=2,
        stem="严重多重共线性的主要后果是？",
        options=(
            "A. 系数估计有偏",
            "B. 系数标准误变大、估计不稳定，但预测能力通常不受影响",
            "C. R² 一定很低",
            "D. 模型无法收敛",
        ),
        answer="B",
        explanation="共线性不违反任何 Gauss-Markov 假设，系数仍然无偏，但方差被放大——"
        "表现为「系数很大、标准误也很大」。",
    ),
    _c(
        id="mc-a1", concept="multicollinearity", dimension="application", kind="choice", difficulty=2,
        stem="某变量的 VIF = 12，最合理的解读是？",
        options=(
            "A. 该变量与因变量高度相关",
            "B. 该变量能被其他解释变量相当好地线性解释，系数会不稳定",
            "C. 该变量有 12% 的缺失",
            "D. 模型有 12 个解释变量",
        ),
        answer="B",
        explanation="VIF 衡量的是「这个变量能被其余解释变量解释多少」。VIF=12 意味着共线性较强，"
        "但不涉及因变量。",
        misconception="multicollinearity_drop",
    ),
    _c(
        id="pan-c1", concept="panel", dimension="conceptual", kind="choice", difficulty=2,
        stem="面板数据相对于横截面数据的核心优势是？",
        options=(
            "A. 样本量更大，所以一定更显著",
            "B. 可以控制不随时间变化的个体特征，并区分组内与组间变异",
            "C. 不需要考虑内生性",
            "D. 一定可以得到因果结论",
        ),
        answer="B",
        explanation="面板的价值在于「同一单位多次观测」，因此能把个体固定特征差分掉。"
        "它不能自动解决时变遗漏变量和反向因果。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="pan-a1", concept="panel", dimension="application", kind="choice", difficulty=2,
        stem="一份数据有「企业代码」和「年份」两列，但同一企业同一年有多条记录。这属于什么情况？",
        options=(
            "A. 标准平衡面板",
            "B. 非平衡面板",
            "C. 不构成标准面板：个体—时间组合不唯一，需要先确认粒度或聚合",
            "D. 时间序列",
        ),
        answer="C",
        explanation="面板要求 (个体, 时间) 唯一确定一条记录。重复说明数据粒度更细（例如产品级、事件级），"
        "直接当面板用会重复计数。",
    ),
    # ---------------------------------------------------------------- 经典假设
    _c(
        id="asm-c1", concept="assumptions", dimension="conceptual", kind="choice", difficulty=1,
        stem="下面哪一条**不属于**经典线性回归假设？",
        options=(
            "A. 模型线性于参数",
            "B. 误差项零均值，且与解释变量不相关",
            "C. 同方差且误差无自相关",
            "D. 解释变量必须服从正态分布",
        ),
        answer="D",
        explanation="假设约束的是误差项，不是解释变量。解释变量可以是虚拟变量、偏态分布、甚至固定取值；"
        "要求「X 服从正态」是最常见的记串。正态假设只影响小样本下的精确检验，大样本靠渐近性质。",
        misconception="",
    ),
    _c(
        id="asm-m1", concept="assumptions", dimension="mathematical", kind="numeric", difficulty=2,
        stem="简单回归中 Var(x) = 4，误差方差 σ² = 8，样本量 n = 100。斜率估计的标准误是多少？（保留三位小数）",
        answer="0.1414", tolerance=0.002,
        explanation="SE = √(σ² / (n·Var(x))) = √(8 / 400) = √0.02 ≈ 0.1414。"
        "注意分母里是 n 乘以 x 的方差——样本量翻四倍，标准误才减半。",
    ),
    _c(
        id="asm-a1", concept="assumptions", dimension="application", kind="choice", difficulty=2,
        stem="哪一条假设被违反时，OLS 系数**仍然无偏**，但标准误和 t 检验失效？",
        options=(
            "A. 误差与解释变量不相关（外生性）",
            "B. 同方差",
            "C. 模型线性于参数",
            "D. 样本随机抽样",
        ),
        answer="B",
        explanation="违反同方差只破坏方差公式，不破坏正交性，所以系数无偏、标准误失真。"
        "违反 A 才是系数本身有偏——这两件事后果完全不同，不能混为一谈。",
        misconception="hetero_biased",
    ),
    _c(
        id="asm-j1", concept="assumptions", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「样本量够大，回归假设就不重要了。」请评价。",
        rubric=(
            RubricPoint("大样本只保证部分性质的渐近成立（如正态性、有效性），不修复外生性", ("渐近", "大样本", "中心极限", "正态")),
            RubricPoint("外生性被违反时，样本再大估计也是错的（偏误不随 n 消失）", ("外生", "有偏", "偏误", "不一致")),
            RubricPoint("异方差、自相关在大样本下仍会破坏推断，需要稳健标准误", ("稳健", "异方差", "自相关", "标准误")),
        ),
        explanation="「大样本」解决的是分布近似问题，不是识别问题。"
        "偏误是系统性的，不会因为样本变大而消失——这是计量经济学最该记住的一条。",
        misconception="",
    ),
    # ---------------------------------------------------------------- 自相关
    _c(
        id="ac-c1", concept="autocorr", dimension="conceptual", kind="choice", difficulty=2,
        stem="自相关最典型地出现在什么数据里？",
        options=(
            "A. 独立抽样的横截面数据",
            "B. 时间序列，或面板中同一个体跨年份的观测",
            "C. 只有虚拟变量的数据",
            "D. 样本量很小的数据",
        ),
        answer="B",
        explanation="自相关是「相邻观测的误差彼此相关」。时间序列天然相邻；面板里同一企业的相邻年份同理。"
        "横截面若抽样独立，一般不存在这个问题。",
    ),
    _c(
        id="ac-m1", concept="autocorr", dimension="mathematical", kind="numeric", difficulty=2,
        stem="Durbin-Watson 统计量近似等于 2(1 − ρ̂)。若残差的一阶自相关系数 ρ̂ = 0.3，DW 约等于多少？",
        answer="1.4", tolerance=0.01,
        explanation="DW ≈ 2 × (1 − 0.3) = 1.4。DW 接近 2 表示无自相关，明显小于 2 是正自相关，大于 2 是负自相关。",
    ),
    _c(
        id="ac-a1", concept="autocorr", dimension="application", kind="choice", difficulty=2,
        stem="时间序列回归的 DW 统计量只有 0.6，你应该优先怎么处理？",
        options=(
            "A. 忽略它，DW 只是参考指标",
            "B. 使用 HAC（Newey-West）标准误，并按滞后阶数说明选择依据",
            "C. 删掉一部分观测让 DW 回到 2",
            "D. 把因变量取对数",
        ),
        answer="B",
        explanation="正自相关会让常规标准误偏小、t 值虚高。HAC 标准误在保留系数估计的前提下修正推断。"
        "删样本会破坏时间结构，取对数不改变误差的相关性。",
    ),
    _c(
        id="ac-j1", concept="autocorr", dimension="judgment", kind="short", difficulty=3,
        stem="有人说：「在回归里加一个滞后因变量，自相关就解决了。」请评价。",
        rubric=(
            RubricPoint("加入滞后因变量会改变模型含义，把序列相关「吸收」进结构而不是消除问题", ("含义", "吸收", "结构", "动态模型")),
            RubricPoint("动态面板会带来 Nickell 偏误，需要 GMM 等工具变量方法", ("Nickell", "动态面板", "GMM", "工具变量", "偏误")),
            RubricPoint("应区分「修正推断」与「改变设定」两件事", ("推断", "设定", "标准误", "识别")),
        ),
        explanation="加滞后项是把模型改成动态形式，不是修 bug。改完之后估计量性质也变了——"
        "短面板下固定效应 + 滞后因变量会产生系统性偏误。",
        misconception="",
    ),
    # ---------------------------------------------------------------- 随机效应
    _c(
        id="re-c1", concept="re", dimension="conceptual", kind="choice", difficulty=3,
        stem="随机效应（RE）相对于固定效应（FE）的关键假设是？",
        options=(
            "A. 误差必须同方差",
            "B. 个体效应与所有解释变量都不相关",
            "C. 样本必须是平衡面板",
            "D. 因变量必须有界",
        ),
        answer="B",
        explanation="RE 把个体效应当作随机误差的一部分，这要求它与解释变量正交。"
        "一旦个体效应与 x 相关，RE 就有遗漏变量偏误；FE 允许二者任意相关，代价是吸收掉所有不随时间变化的变异。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="re-m1", concept="re", dimension="mathematical", kind="numeric", difficulty=2,
        stem="一个平衡面板：60 家企业、8 年、2 个随时间变化的解释变量。个体固定效应模型（不含时间效应）的残差自由度是多少？",
        answer="418", tolerance=0.5,
        explanation="df = N·T − N − k = 480 − 60 − 2 = 418。组内去均值吃掉了 N 个自由度（每个个体一个均值），"
        "这是固定效应「昂贵」的地方——个体越多，损失越大。",
    ),
    _c(
        id="re-a1", concept="re", dimension="application", kind="choice", difficulty=2,
        stem="你关心的核心变量是「企业所在省份」（样本期内不变）。应该用哪个模型？",
        options=(
            "A. 企业固定效应，反正最稳妥",
            "B. 随机效应（或组间估计量），因为省份不随时间变化会被 FE 完全吸收",
            "C. 企业固定效应 + 把省份当控制变量",
            "D. 混合 OLS，不需要考虑个体效应",
        ),
        answer="B",
        explanation="不随时间变化的变量在 FE 里恒被吸收，系数估不出来。想识别它的作用只能用 RE、组间估计量，"
        "或改用「省份 × 年份」层面的变异。这不是妥协，是数据结构决定的可能性边界。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="re-j1", concept="re", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「随机效应更有效，所以优先用随机效应。」请评价。",
        rubric=(
            RubricPoint("有效性以「个体效应与解释变量不相关」成立为前提", ("假设", "不相关", "前提", "正交")),
            RubricPoint("该假设不成立时 RE 有偏且不一致，效率再高也没意义", ("有偏", "不一致", "偏误")),
            RubricPoint("应先用 Hausman 或 Mundlak 检验判断，再决定", ("Hausman", "Mundlak", "检验")),
        ),
        explanation="「更有效」是条件性的评价。估计量先要一致，再谈方差大小——"
        "一个方差很小但收敛到错误值的估计量，比有偏但方向对的更危险。",
        misconception="fe_endogeneity",
    ),
    # ---------------------------------------------------------------- 工具变量
    _c(
        id="iv-c1", concept="iv", dimension="conceptual", kind="choice", difficulty=3,
        stem="一个有效的工具变量必须同时满足哪两个条件？",
        options=(
            "A. 与因变量相关、与误差项不相关",
            "B. 与内生解释变量相关（相关性）、且只通过该变量影响因变量（外生性/排除性限制）",
            "C. 与所有解释变量都不相关",
            "D. 样本量足够大、方差足够小",
        ),
        answer="B",
        explanation="相关性保证工具能「推动」内生变量；排除性限制保证它不会另开一条影响 y 的通路。"
        "第二个条件原则上无法直接检验，只能靠制度背景论证——这是 IV 最脆弱的地方。",
        misconception="",
    ),
    _c(
        id="iv-m1", concept="iv", dimension="mathematical", kind="numeric", difficulty=3,
        stem="Wald 形式的 IV 估计为 Cov(z, y) / Cov(z, x)。若 Cov(z, y) = 0.6，Cov(z, x) = 0.4，IV 估计值是多少？",
        answer="1.5", tolerance=0.01,
        explanation="0.6 / 0.4 = 1.5。分母就是「相关性」的大小——分母越接近 0，估计越不稳定，"
        "这正是弱工具变量问题的数学来源。",
    ),
    _c(
        id="iv-a1", concept="iv", dimension="application", kind="choice", difficulty=3,
        stem="一阶段回归的 F 统计量只有 3.2。最直接的后果是？",
        options=(
            "A. 不影响，只要样本够大就行",
            "B. 弱工具变量：IV 估计在小样本下偏误大、标准误大，推断不可靠",
            "C. IV 估计变成无偏的",
            "D. 可以直接改用 OLS",
        ),
        answer="B",
        explanation="弱工具意味着分母很小，估计对数据的微小扰动极其敏感，分布也不再近似正态。"
        "经验门槛通常要求一阶段 F > 10，但仍需报告并讨论。",
    ),
    _c(
        id="iv-j1", concept="iv", dimension="judgment", kind="short", difficulty=3,
        stem="工具变量的外生性（排除性限制）无法直接检验。研究者应当如何论证？",
        rubric=(
            RubricPoint("用制度背景和理论说明工具只通过内生变量影响结果", ("制度", "理论", "机制", "排除性", "渠道")),
            RubricPoint("多工具时可用过度识别检验（Sargan/Hansen）", ("过度识别", "Sargan", "Hansen", "J 检验")),
            RubricPoint("做敏感性分析：换工具、换样本、看结果是否稳定", ("敏感性", "稳健", "换工具", "子样本")),
        ),
        explanation="外生性本质是一个理论主张，不是统计结论。能做的是：把机制讲清楚、"
        "在有多个工具时做过度识别检验、并展示结果对工具选择不敏感。",
        misconception="",
    ),
    # ---------------------------------------------------------------- 双重差分
    _c(
        id="did-c1", concept="did", dimension="conceptual", kind="choice", difficulty=3,
        stem="双重差分（DID）识别的是什么？",
        options=(
            "A. 处理组在政策后的平均水平",
            "B. 处理组前后变化减去对照组前后变化",
            "C. 处理组与对照组的水平差异",
            "D. 政策实施当年的跳变",
        ),
        answer="B",
        explanation="DID 用对照组的变化作为「如果没有政策会怎样」的估计，两者相减才剔除共同趋势。"
        "单看处理组前后变化会把时间趋势算成政策效应。",
    ),
    _c(
        id="did-m1", concept="did", dimension="mathematical", kind="numeric", difficulty=2,
        stem="处理组政策前 10、政策后 14；对照组同期从 8 变到 9。DID 估计值是多少？",
        answer="3", tolerance=0.01,
        explanation="(14 − 10) − (9 − 8) = 4 − 1 = 3。对照组涨了 1，说明有共同趋势，"
        "处理组的 4 里面有 1 是趋势、3 才是政策效应。",
    ),
    _c(
        id="did-a1", concept="did", dimension="application", kind="choice", difficulty=3,
        stem="事件研究图显示，政策前处理组与对照组的走势就不平行。应当怎么办？",
        options=(
            "A. 忽略，DID 只看政策后",
            "B. 平行趋势不成立时 DID 有偏，需要换识别策略或加协变量/合成控制",
            "C. 把样本期缩短到政策后",
            "D. 改用固定效应就没问题",
        ),
        answer="B",
        explanation="平行趋势是 DID 的核心假设，前趋势不平行说明对照组不是好的反事实。"
        "缩短样本期会把「趋势差异」藏起来，而不是消除它。",
    ),
    _c(
        id="did-j1", concept="did", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「DID 要求处理组和对照组在政策前完全一样。」这句话哪里不准确？",
        rubric=(
            RubricPoint("要求的是趋势平行，不是水平相同", ("趋势", "平行", "水平", "一样")),
            RubricPoint("两组可以在水平上存在固定差异，DID 会把它差掉", ("固定差异", "水平差异", "差掉", "差分")),
            RubricPoint("还应关注组成变化、预期效应和处理时点异质性", ("组成", "预期", "异质", "时点", "交错")),
        ),
        explanation="DID 允许两组基线不同，只要「变化趋势」可比。把平行趋势误记成「水平相同」，"
        "会让人以为只有随机分组才能做 DID，从而放弃很多本来可用的准实验。",
    ),
    # ---------------------------------------------------------------- 单位根
    _c(
        id="ur-c1", concept="unitroot", dimension="conceptual", kind="choice", difficulty=3,
        stem="序列存在单位根意味着什么？",
        options=(
            "A. 均值随时间不变",
            "B. 冲击具有永久性，序列非平稳，两个独立随机游走回归会出现伪回归",
            "C. 方差为零",
            "D. 一定存在季节性",
        ),
        answer="B",
        explanation="单位根下冲击不会衰减，序列围绕随机趋势漂移。此时 t 检验的分布不再标准，"
        "两条无关的随机游走也能回归出很高的 R²——这就是伪回归。",
        misconception="",
    ),
    _c(
        id="ur-m1", concept="unitroot", dimension="mathematical", kind="numeric", difficulty=3,
        stem="AR(1) 过程 y_t = 0.9·y_{t−1} + e_t。一次单位冲击的长期累积效应（长期乘数）是多少？",
        answer="10", tolerance=0.05,
        explanation="长期乘数 = 1/(1 − 0.9) = 10。系数越接近 1，冲击越持久；等于 1 时发散（单位根）。",
    ),
    _c(
        id="ur-a1", concept="unitroot", dimension="application", kind="choice", difficulty=3,
        stem="两个 I(1) 序列做回归，R² = 0.95，但 DW = 0.3。最可能的解释是？",
        options=(
            "A. 关系非常强，可以直接用",
            "B. 可能是伪回归：高 R² 来自共同趋势，需先做协整检验",
            "C. 样本量不够",
            "D. 存在异方差",
        ),
        answer="B",
        explanation="高 R² + 极低 DW 是伪回归的典型组合：残差强正自相关，说明模型没有吸收趋势。"
        "正确做法是先检验单位根与协整，再决定用水平值、差分还是误差修正模型。",
    ),
    _c(
        id="ur-j1", concept="unitroot", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「既然有单位根，全部差分后再回归最安全。」请评价。",
        rubric=(
            RubricPoint("差分会丢掉长期（水平）关系的信息", ("长期", "水平", "信息", "丢失")),
            RubricPoint("若变量间存在协整，差分模型是设定错误，应使用误差修正模型", ("协整", "误差修正", "ECM")),
            RubricPoint("应先做单位根与协整检验，再决定设定", ("检验", "单位根", "协整")),
        ),
        explanation="差分是「保险但可能过度」的做法。如果变量协整，差分会把长期关系差没，"
        "只剩短期动态——结论完全不同。先检验，再决定。",
    ),
    # ---------------------------------------------------------------- 补齐各概念缺口
    _c(
        id="r2-m1", concept="r2", dimension="mathematical", kind="numeric", difficulty=2,
        stem="R² = 1 − SSR/SST。若总平方和 SST = 200，残差平方和 SSR = 50，R² 是多少？",
        answer="0.75", tolerance=0.005,
        explanation="R² = 1 − 50/200 = 0.75。它衡量的是「被解释掉的方差占比」，"
        "所以 R² 永远在 0 到 1 之间（含常数项时）。",
        misconception="r2_goodness",
    ),
    _c(
        id="ols-a1", concept="ols", dimension="application", kind="choice", difficulty=2,
        stem="你想估计「x 每上升 1%，y 平均上升百分之几」，应该怎么设定模型？",
        options=(
            "A. y 对 x 做水平值回归",
            "B. ln(y) 对 ln(x) 回归（双对数）",
            "C. ln(y) 对 x 回归",
            "D. y 对 ln(x) 回归",
        ),
        answer="B",
        explanation="双对数模型的斜率就是弹性：x 变动 1%，y 变动 β%。"
        "半对数（只有一边取对数）给出的是「半弹性」，含义不同。",
    ),
    _c(
        id="ols-j1", concept="ols", dimension="judgment", kind="short", difficulty=2,
        stem="有人报告「系数为 0.3，所以 x 每增加 1 单位，y 增加 0.3」。这个解读在哪些情况下不成立？",
        rubric=(
            RubricPoint("模型含对数或交互项时，系数不是边际效应", ("对数", "交互", "弹性", "非线性")),
            RubricPoint("存在遗漏变量或内生性时，系数不能作因果解读", ("遗漏", "内生", "因果", "偏误")),
            RubricPoint("变量经过标准化时，系数单位是标准差而非原始单位", ("标准化", "标准差", "单位")),
        ),
        explanation="系数的含义完全由设定决定。同一句「每增加 1 单位」在双对数、交互项、标准化变量下含义各不相同，"
        "所以报告系数时必须同时说明模型形式和变量单位。",
        misconception="correlation_causal",
    ),
    _c(
        id="se-m1", concept="se", dimension="mathematical", kind="numeric", difficulty=2,
        stem="某系数估计为 0.8，标准误为 0.4。95% 置信区间的半宽约是多少？（用 1.96 作为临界值，保留三位小数）",
        answer="0.784", tolerance=0.01,
        explanation="半宽 = 1.96 × 0.4 = 0.784，区间为 [0.016, 1.584]。"
        "区间很宽说明估计精度低——这比「显著」两个字信息量大得多。",
    ),
    _c(
        id="se-j1", concept="se", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「标准误小，说明效应大。」请评价。",
        rubric=(
            RubricPoint("标准误衡量的是估计精度，不是效应大小", ("精度", "估计", "效应大小", "不反映")),
            RubricPoint("标准误小可能只是因为样本量大或变量方差大", ("样本量", "方差", "样本")),
            RubricPoint("效应大小要看点估计及其经济意义（如标准差倍数）", ("点估计", "经济意义", "标准差", "置信区间")),
        ),
        explanation="标准误和效应大小是两个维度：一个说「测得准不准」，一个说「有多大」。"
        "大样本能让很小的效应也变得统计显著，这正是要报告经济意义的原因。",
        misconception="pvalue_effect",
    ),
    _c(
        id="mc-m1", concept="multicollinearity", dimension="mathematical", kind="numeric", difficulty=2,
        stem="VIF = 1/(1 − R²ⱼ)，其中 R²ⱼ 是该变量对其余解释变量回归的 R²。若 R²ⱼ = 0.8，VIF 是多少？",
        answer="5", tolerance=0.01,
        explanation="VIF = 1/(1 − 0.8) = 5。VIF 为 5 意味着该系数的方差被共线性放大了 5 倍，"
        "标准误相应放大 √5 ≈ 2.24 倍。",
    ),
    _c(
        id="mc-j1", concept="multicollinearity", dimension="judgment", kind="short", difficulty=2,
        stem="有人一发现共线性就把「不显著的那个变量」删掉。请评价这个做法。",
        rubric=(
            RubricPoint("共线性不导致偏误，删变量才可能引入遗漏变量偏误", ("偏误", "遗漏", "无偏")),
            RubricPoint("删掉哪个变量应由理论和研究问题决定，不能看显著性", ("理论", "研究问题", "显著性")),
            RubricPoint("共线性的正确应对是合并变量、增大样本或改变识别来源", ("合并", "样本", "识别", "主成分")),
        ),
        explanation="共线性只是让估计变不精确，不会让估计变错。按显著性删变量等于用数据替你做理论决定，"
        "还会把真实变量的作用推到其他变量身上。",
        misconception="multicollinearity_drop",
    ),
    _c(
        id="pan-m1", concept="panel", dimension="mathematical", kind="numeric", difficulty=1,
        stem="60 家企业、8 年的平衡面板本应有 480 条观测，实际只有 420 条。缺失率是多少？（填小数，如 0.1）",
        answer="0.125", tolerance=0.005,
        explanation="(480 − 420) / 480 = 0.125，即 12.5%。非平衡面板本身不是问题，"
        "但要知道缺的是谁、为什么缺——如果缺失与因变量相关，估计会有选择性偏误。",
    ),
    _c(
        id="pan-j1", concept="panel", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「面板数据比横截面好，所以能拿到面板就一定用面板。」请评价。",
        rubric=(
            RubricPoint("面板的优势是控制不随时间变化的个体特征，前提是存在组内变异", ("组内", "个体特征", "变异")),
            RubricPoint("若核心变量几乎不随时间变化，固定效应会吸收掉它，反而估不出来", ("吸收", "不随时间", "估不出")),
            RubricPoint("面板还会带来序列相关、非平衡、样本流失等新问题", ("序列相关", "非平衡", "样本")),
        ),
        explanation="面板是「更强的工具」，但也要求更强的数据结构支撑。"
        "没有组内变异的变量在面板里反而更难识别——这是很多初学者的盲区。",
        misconception="fe_endogeneity",
    ),
    # ---------------------------------------------------------------- OLS 补充
    _c(
        id="ols-c2", concept="ols", dimension="conceptual", kind="choice", difficulty=1,
        stem="OLS 里的「线性」指的是什么？",
        options=(
            "A. 因变量与解释变量在散点图上排成一条直线",
            "B. 模型对参数是线性的（x 可以是平方、对数、交互项）",
            "C. 解释变量必须是连续变量",
            "D. 残差必须随 x 线性递减",
        ),
        answer="B",
        explanation="「线性于参数」只要求对 β 线性。y = β₀ + β₁x² 仍是线性模型；"
        "而 y = 1/(β₀ + β₁x) 不是。把「线性」理解成「画出来是直线」是最常见的偏差。",
    ),
    _c(
        id="ols-c3", concept="ols", dimension="conceptual", kind="choice", difficulty=2,
        stem="含常数项的 OLS 估计，残差一定满足下面哪一条？",
        options=(
            "A. 残差与每个解释变量正交，且均值为 0",
            "B. 残差服从正态分布",
            "C. 残差方差处处相等",
            "D. 残差平方和等于 0",
        ),
        answer="A",
        explanation="这是正规方程的直接结果，不需要任何分布假设。正态、同方差都是额外假设，"
        "OLS 估计本身不要求它们——只有做小样本推断时才需要。",
    ),
    _c(
        id="ols-m2", concept="ols", dimension="mathematical", kind="numeric", difficulty=2,
        stem="简单回归的斜率等于 Cov(x, y) / Var(x)。若 Cov(x, y) = 3，Var(x) = 1.5，斜率是多少？",
        answer="2", tolerance=0.01,
        explanation="3 / 1.5 = 2。这个式子说明：斜率同时取决于「x 与 y 同向变动的程度」和「x 自身的波动幅度」。"
        "分母越大，同样的协方差对应的斜率越小。",
    ),
    _c(
        id="ols-m3", concept="ols", dimension="mathematical", kind="choice", difficulty=2,
        stem="双对数模型 ln(y) = α + β·ln(x) 估计出 β = 0.3。正确解释是？",
        options=(
            "A. x 增加 1 单位，y 增加 0.3 单位",
            "B. x 增加 1%，y 平均增加 0.3%",
            "C. x 增加 1%，y 增加 0.3 单位",
            "D. y 的方差有 30% 被 x 解释",
        ),
        answer="B",
        explanation="双对数模型的斜率就是弹性。半对数（只有一边取对数）才是「百分比对单位」或「单位对百分比」，"
        "含义完全不同——报告时必须写清模型形式。",
    ),
    _c(
        id="ols-a2", concept="ols", dimension="application", kind="choice", difficulty=2,
        stem="数据里有几个极端值，把回归线明显拉偏。最稳妥的处理顺序是？",
        options=(
            "A. 直接删掉这些观测，样本越干净越好",
            "B. 先确认是否录入错误；不是错误就缩尾处理并报告缩尾规则，同时做一次稳健回归对照",
            "C. 把因变量取对数，极端值就自动消失了",
            "D. 增加样本量，极端值的影响会被稀释",
        ),
        answer="B",
        explanation="删观测等于改变研究总体，必须说明理由。缩尾（winsorize）要写明分位点，"
        "并且应该报告「缩尾前后结论是否一致」——不一致本身就是重要发现。",
    ),
    _c(
        id="ols-a3", concept="ols", dimension="application", kind="choice", difficulty=2,
        stem="什么情况下才应该把回归设定为「过原点」（不加常数项）？",
        options=(
            "A. 只要 R² 更高就可以",
            "B. 当理论上明确要求 x = 0 时 y 必须为 0",
            "C. 样本量较小时可以省略常数项",
            "D. 变量已经标准化时不需要常数项",
        ),
        answer="B",
        explanation="强制过原点是一个很强的约束：若真实截距不为 0，斜率估计会有偏，R² 甚至可能为负。"
        "「R² 变高」不是理由，因为两种设定的 R² 定义都不同，不可直接比较。",
    ),
    _c(
        id="ols-j2", concept="ols", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「模型里变量越多，拟合越好，所以控制变量越多越好。」请评价。",
        rubric=(
            RubricPoint("R² 随变量增加机械性不下降，不能作为「更好」的依据", ("机械", "不下降", "必然", "R²")),
            RubricPoint("过多变量会损失自由度、放大方差，产生过拟合", ("自由度", "过拟合", "方差", "精度")),
            RubricPoint("控制变量应由理论与识别需要决定，并说明每个变量的作用渠道", ("理论", "识别", "渠道", "机制")),
        ),
        explanation="「拟合更好」和「估计更可信」是两件事。加变量让 R² 单调上升是代数性质，不是证据；"
        "真正要问的是：这个变量凭什么进模型，它控制了哪条竞争性渠道。",
        misconception="more_controls_better",
    ),
    _c(
        id="ols-j3", concept="ols", dimension="judgment", kind="choice", difficulty=3,
        stem="核心系数不显著，但点估计的经济意义很大（例如相当于 0.4 个标准差）。最恰当的做法是？",
        options=(
            "A. 不显著就是不重要，不必报告",
            "B. 报告点估计与置信区间，讨论统计功效与样本限制，说明这个区间排除了多大的效应",
            "C. 换一个更宽松的显著性水平让它显著",
            "D. 加入更多控制变量，直到它显著为止",
        ),
        answer="B",
        explanation="不显著有两种可能：真的没有效应，或者样本不足以分辨。置信区间能区分这两者——"
        "如果区间是 [−0.05, 0.85]，说明数据既不能证实也不能排除大效应。C、D 都是 p-hacking。",
        misconception="pvalue_null",
    ),
    # ---------------------------------------------------------------- 经典假设补充
    _c(
        id="asm-c2", concept="assumptions", dimension="conceptual", kind="choice", difficulty=1,
        stem="Gauss-Markov 定理保证 OLS 是 BLUE，关键额外条件是哪一组？",
        options=(
            "A. 误差服从正态分布、样本随机",
            "B. 同方差、误差无自相关",
            "C. 解释变量服从正态分布",
            "D. 样本量足够大",
        ),
        answer="B",
        explanation="BLUE 只需要线性、外生、同方差、无自相关。正态假设只在「精确的小样本 t/F 检验」时才需要，"
        "大样本靠中心极限定理——把正态当成 BLUE 的条件是常见混淆。",
    ),
    _c(
        id="asm-c3", concept="assumptions", dimension="conceptual", kind="choice", difficulty=3,
        stem="「严格外生」E(u | 全部时期的 x) = 0 比「同期外生」E(u_t | x_t) = 0 更强，强在哪里？",
        options=(
            "A. 它要求误差方差恒定",
            "B. 它排除了「未来的 x 影响当前的误差」，因此也排除了用当期 x 反馈调整的情形",
            "C. 它要求样本量更大",
            "D. 两者在实践上没有区别",
        ),
        answer="B",
        explanation="同期外生允许「本期的冲击影响下一期的 x」（反馈），严格外生不允许。"
        "时间序列里这个差别很关键：有反馈时 OLS 有偏，需要工具变量或动态模型。",
    ),
    _c(
        id="asm-m2", concept="assumptions", dimension="mathematical", kind="numeric", difficulty=2,
        stem="简单回归中 Var(x) = 9，误差方差 σ² = 36，样本量 n = 100。斜率估计的标准误是多少？",
        answer="0.2", tolerance=0.005,
        explanation="SE = √(σ² / (n·Var(x))) = √(36 / 900) = √0.04 = 0.2。"
        "注意分母是 n 乘以 x 的方差：x 的变异越大，斜率估得越准。",
    ),
    _c(
        id="asm-m3", concept="assumptions", dimension="mathematical", kind="choice", difficulty=3,
        stem="真实模型含变量 z，但回归里遗漏了它。若 z 与 x 正相关，且 z 对 y 的系数为正，那么 x 的系数会？",
        options=(
            "A. 向上偏（高估）",
            "B. 向下偏（低估）",
            "C. 无偏，只是标准误变大",
            "D. 无法判断，取决于样本量",
        ),
        answer="A",
        explanation="偏误方向 = sign(Corr(x,z)) × sign(β_z) = (+) × (+) = 正。"
        "这就是遗漏变量偏误公式的用法：先判断两件事的符号，再判断方向，不需要算具体数值。",
    ),
    _c(
        id="asm-a2", concept="assumptions", dimension="application", kind="choice", difficulty=2,
        stem="检验发现核心解释变量与误差项相关（内生）。最直接的补救方向是？",
        options=(
            "A. 改用稳健标准误",
            "B. 找一个与 x 相关、但不直接影响 y 的工具变量，用 2SLS 估计",
            "C. 增加样本量",
            "D. 把 y 取对数",
        ),
        answer="B",
        explanation="内生性破坏的是「系数本身」，稳健标准误只修推断、不修系数；增加样本只会让偏误估得更精确。"
        "能处理系数偏误的只有识别策略（IV、DID、断点等）。",
        misconception="cluster_fix",
    ),
    _c(
        id="asm-a3", concept="assumptions", dimension="application", kind="choice", difficulty=3,
        stem="你只观测到「已上市」公司的财务数据，用它研究「企业规模与创新」的关系。最需要担心的是？",
        options=(
            "A. 异方差",
            "B. 样本选择偏误：能否上市本身与规模、创新相关，样本不是总体的随机抽样",
            "C. 多重共线性",
            "D. 单位根",
        ),
        answer="B",
        explanation="上市门槛是一道筛选：规模小、创新弱的企业被系统性排除。这类偏误不会因样本变大而消失，"
        "需要 Heckman 类方法或在文中明确说明结论只适用于上市公司。",
        misconception="dropna_ok",
    ),
    _c(
        id="asm-j2", concept="assumptions", dimension="judgment", kind="short", difficulty=2,
        stem="有人主张：「把能拿到的变量全部放进回归，就接近因果了。」请评价。",
        rubric=(
            RubricPoint("遗漏变量偏误只在「被遗漏的变量可观测且被控制」时才可能缓解", ("可观测", "遗漏", "控制")),
            RubricPoint("不可观测因素（能力、偏好）与随时间变化的冲击仍然存在", ("不可观测", "时变", "冲击", "能力")),
            RubricPoint("因果需要识别策略，而不是变量堆叠；过多控制还会引入坏控制问题", ("识别", "坏控制", "中介", "过度控制")),
        ),
        explanation="「控制得越多越接近因果」隐含假设是「所有混杂因素都可观测」。现实中恰好相反："
        "最关键的混杂往往不可观测。而且控制中介变量或对撞变量，反而会制造偏误。",
        misconception="more_controls_better",
    ),
    _c(
        id="asm-j3", concept="assumptions", dimension="judgment", kind="choice", difficulty=2,
        stem="下面哪个模型**违反**了「线性于参数」的假设？",
        options=(
            "A. y = β₀ + β₁x + β₂x²",
            "B. y = β₀ + β₁ln(x)",
            "C. y = 1 / (β₀ + β₁x)",
            "D. y = β₀ + β₁x + β₂(x × z)",
        ),
        answer="C",
        explanation="前三项对 β 都是线性的（可以看成不同解释变量的线性组合），只有 C 把 β 放进了分母。"
        "这类模型要用非线性最小二乘或变换后估计。",
    ),
    # ---------------------------------------------------------------- 标准误补充
    _c(
        id="se-c2", concept="se", dimension="conceptual", kind="choice", difficulty=1,
        stem="「标准误」和「标准差」的区别是？",
        options=(
            "A. 两者是同一个东西的不同叫法",
            "B. 标准差描述变量本身的离散程度；标准误描述估计量在不同样本间的波动",
            "C. 标准误一定大于标准差",
            "D. 标准误只在时间序列里有意义",
        ),
        answer="B",
        explanation="标准差是数据的性质，标准误是估计量的性质。同一份数据里，变量的标准差可能很大，"
        "而系数估计的标准误很小——因为后者还取决于样本量和 x 的变异。",
    ),
    _c(
        id="se-c3", concept="se", dimension="conceptual", kind="choice", difficulty=2,
        stem="自由度从 5 增加到 500，t 分布 5% 双侧临界值会怎样变化？",
        options=(
            "A. 从约 2.57 降到接近 1.96",
            "B. 从 1.96 升到约 2.57",
            "C. 保持不变",
            "D. 趋于无穷",
        ),
        answer="A",
        explanation="小样本下 t 分布尾部更厚，临界值更大；自由度增大后收敛到标准正态的 1.96。"
        "这就是「小样本要用 t 表」的原因——用 1.96 会高估显著性。",
    ),
    _c(
        id="se-m2", concept="se", dimension="mathematical", kind="numeric", difficulty=2,
        stem="其他条件不变，要让系数估计的标准误减半，样本量大约要变成原来的几倍？",
        answer="4", tolerance=0.05,
        explanation="SE ∝ 1/√n，所以标准误减半需要样本量变为 4 倍。"
        "这也解释了为什么「再收集一点数据」往往解决不了精度问题——需要的是成倍增加。",
    ),
    _c(
        id="se-m3", concept="se", dimension="mathematical", kind="choice", difficulty=2,
        stem="在 5% 显著性水平下，双侧检验「系数显著」与 95% 置信区间的关系是？",
        options=(
            "A. 置信区间越宽越显著",
            "B. 置信区间不包含 0 等价于 p < 0.05",
            "C. 两者没有必然联系",
            "D. 只有大样本下才等价",
        ),
        answer="B",
        explanation="两者是同一件事的两种表达。所以报告置信区间比只报 p 值信息量更大："
        "它同时告诉你效应可能有多大、多小。",
    ),
    _c(
        id="se-a2", concept="se", dimension="application", kind="choice", difficulty=3,
        stem="面板数据按「省份」聚类，但样本里只有 8 个省份。聚类标准误最可能的问题是？",
        options=(
            "A. 没有问题，聚类数不影响结果",
            "B. 聚类数太少时聚类标准误本身不可靠，可能严重低估，需用 wild bootstrap 或明确说明局限",
            "C. 应该改成按企业聚类就一定正确",
            "D. 应该改用常规标准误",
        ),
        answer="B",
        explanation="聚类稳健标准误的渐近性质依赖聚类数足够多（经验上 30–50 以上）。"
        "8 个类时它本身就有很大抽样误差，报告时不能假装它是精确的。",
    ),
    _c(
        id="se-a3", concept="se", dimension="application", kind="choice", difficulty=3,
        stem="你想说明「x₁ 的效应比 x₂ 大」。正确的做法是？",
        options=(
            "A. 比较两个系数的 t 值，谁大谁就更强",
            "B. 直接比较两个系数的点估计大小即可",
            "C. 对「β₁ − β₂ = 0」做线性约束检验（或看二者差值的置信区间）",
            "D. 分别看两个 95% 置信区间是否重叠",
        ),
        answer="C",
        explanation="两个系数各自显著，不代表它们的差显著；置信区间重叠也不代表差异不显著。"
        "正确做法是检验差值本身——这是一个联合假设。",
    ),
    _c(
        id="se-j2", concept="se", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「置信区间很宽，说明效应很小。」请评价。",
        rubric=(
            RubricPoint("区间宽说明估计不精确，而不是效应小", ("不精确", "精度", "不确定", "宽")),
            RubricPoint("区间可能同时包含小效应与大效应，数据无法区分", ("包含", "大效应", "无法区分", "范围")),
            RubricPoint("应结合点估计与样本量/功效讨论，而不是用区间宽度反推效应", ("点估计", "样本量", "功效")),
        ),
        explanation="宽区间的意思是「我不知道」，不是「效应小」。一个 [−0.2, 1.8] 的区间既容得下可忽略的效应，"
        "也容得下很大的效应——诚实说法是「数据不足以判断」。",
        misconception="pvalue_effect",
    ),
    _c(
        id="se-j3", concept="se", dimension="judgment", kind="choice", difficulty=2,
        stem="一项研究做了 20 个回归，其中一个 p = 0.03。最合理的判断是？",
        options=(
            "A. 这个结果可以直接作为主要发现",
            "B. 需要先考虑多重检验问题：20 次检验里出现一次 p < 0.05 并不意外",
            "C. p = 0.03 比 p = 0.05 小，所以效应更大",
            "D. 只要样本量大就不存在这个问题",
        ),
        answer="B",
        explanation="在 20 次独立检验中，至少一次 p < 0.05 的概率约为 1 − 0.95²⁰ ≈ 64%。"
        "应当报告全部检验、做 Bonferroni/FDR 校正，或把该结果明确标为探索性。",
        misconception="p_hacking",
    ),
    # ---------------------------------------------------------------- p 值补充
    _c(
        id="p-c2", concept="pvalue", dimension="conceptual", kind="choice", difficulty=1,
        stem="p 值的定义是什么？",
        options=(
            "A. 原假设为真的概率",
            "B. 在原假设成立的条件下，得到当前或更极端结果的概率",
            "C. 备择假设为真的概率",
            "D. 结论出错的概率",
        ),
        answer="B",
        explanation="p 值的前提是「原假设成立」，算的是数据的罕见程度，不是假设的可信度。"
        "「p 值就是原假设为真的概率」是最普遍的误解。",
        misconception="pvalue_null",
    ),
    _c(
        id="p-c3", concept="pvalue", dimension="conceptual", kind="choice", difficulty=2,
        stem="同一个系数，双侧检验的 p 值是 0.06。若改成方向已知的单侧检验，p 值约为？",
        options=(
            "A. 0.12",
            "B. 0.03",
            "C. 仍是 0.06",
            "D. 无法换算",
        ),
        answer="B",
        explanation="对称分布下，单侧 p 值约为双侧的一半。但「看到数据再决定单侧」是作弊——"
        "方向必须在看结果之前就定下来。",
    ),
    _c(
        id="p-m2", concept="pvalue", dimension="mathematical", kind="numeric", difficulty=2,
        stem="自由度较大时，t = 2.58 对应的双侧 p 值约是多少？（填小数，如 0.05）",
        answer="0.01", tolerance=0.005,
        explanation="|t| = 2.58 对应双侧 1%，|t| = 1.96 对应 5%，|t| = 3.29 对应 0.1%。"
        "记住这三组数，比每次查表快得多。",
    ),
    _c(
        id="p-m3", concept="pvalue", dimension="mathematical", kind="choice", difficulty=2,
        stem="95% 置信区间对应的显著性水平 α 是多少？",
        options=(
            "A. 0.01",
            "B. 0.05",
            "C. 0.10",
            "D. 0.95",
        ),
        answer="B",
        explanation="置信水平 = 1 − α，所以 95% 区间对应 α = 0.05。"
        "「95% 置信区间」的 95% 说的是「重复抽样时约 95% 的区间会覆盖真值」，不是真值有 95% 概率落在这次区间里。",
    ),
    _c(
        id="p-a2", concept="pvalue", dimension="application", kind="choice", difficulty=2,
        stem="核心系数 p = 0.051，恰好没过 5% 的线。最恰当的报告方式是？",
        options=(
            "A. 写成「不显著」，然后不提这个结果",
            "B. 报告点估计、置信区间和精确 p 值，说明证据强度，不做「显著/不显著」的二元结论",
            "C. 把显著性水平改成 10% 让它显著",
            "D. 删掉一个控制变量看能否降到 0.05 以下",
        ),
        answer="B",
        explanation="0.049 和 0.051 在统计上没有实质差别，把它们分成「有发现」和「没发现」是人为的。"
        "连续报告证据强度更诚实，也更能防止 p-hacking。",
        misconception="pvalue_null",
    ),
    _c(
        id="p-a3", concept="pvalue", dimension="application", kind="choice", difficulty=3,
        stem="你比较了 6 个行业的系数，其中 1 个 p = 0.04，其余都不显著。要下「该行业效应不同」的结论，还需要？",
        options=(
            "A. 不需要，p < 0.05 就够了",
            "B. 做多重比较校正，或直接检验「行业间系数是否相等」的联合假设",
            "C. 把其他行业的数据删掉",
            "D. 提高显著性水平到 10%",
        ),
        answer="B",
        explanation="「挑显著的 subgroup 讲故事」是常见的假发现来源。正确做法是检验组间差异本身，"
        "而不是看各组单独的显著性——后者在多次比较下必然出现假阳性。",
        misconception="p_hacking",
    ),
    _c(
        id="p-j2", concept="pvalue", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「p = 0.12，说明 x 对 y 没有影响。」请评价。",
        rubric=(
            RubricPoint("不显著只说明证据不足以拒绝原假设，不等于效应为零", ("不足以", "不等于", "不能拒绝", "没有证据")),
            RubricPoint("应看置信区间：它可能包含有实际意义的效应", ("置信区间", "区间", "范围")),
            RubricPoint("可能是样本量不足/功效低，而不是效应不存在", ("样本量", "功效", "精度")),
        ),
        explanation="「没有证据」和「证据表明没有」是两回事。p = 0.12 时，数据既不能证实也不能排除一个不小的效应——"
        "区间告诉你到底排除了多大的效应。",
        misconception="pvalue_null",
    ),
    _c(
        id="p-j3", concept="pvalue", dimension="judgment", kind="choice", difficulty=3,
        stem="为什么预注册（先登记研究设计与分析计划）能提高研究的可信度？",
        options=(
            "A. 它能让 p 值变小",
            "B. 它限制了「看到结果再选设定」的空间，从而抑制 p-hacking 与选择性报告",
            "C. 它保证结果一定显著",
            "D. 它替代了同行评审",
        ),
        answer="B",
        explanation="预注册不改变数据，改变的是「研究者自由度」。自由度越大，越容易无意中挑出显著的结果。",
        misconception="p_hacking",
    ),
    # ---------------------------------------------------------------- R² 补充
    _c(
        id="r2-c2", concept="r2", dimension="conceptual", kind="choice", difficulty=1,
        stem="调整 R² 与 R² 的关键区别是？",
        options=(
            "A. 调整 R² 对增加变量施加了惩罚，R² 则随变量增加单调不减",
            "B. 调整 R² 一定大于 R²",
            "C. 两者完全相同，只是叫法不同",
            "D. 调整 R² 只用于时间序列",
        ),
        answer="A",
        explanation="调整 R² 用自由度做了修正：加的变量如果没有解释力，调整 R² 会下降。"
        "所以在比较变量个数不同的模型时，应当看调整 R²。",
        misconception="r2_goodness",
    ),
    _c(
        id="r2-c3", concept="r2", dimension="conceptual", kind="choice", difficulty=3,
        stem="R² 有可能为负吗？",
        options=(
            "A. 不可能，R² 的定义保证它在 0 到 1 之间",
            "B. 可能：无常数项回归、或用样本外数据计算时都可能为负",
            "C. 只有在样本量小于 10 时才可能",
            "D. 只有在异方差下才可能",
        ),
        answer="B",
        explanation="含常数项且样本内估计时 0 ≤ R² ≤ 1；但强制过原点，或把训练得到的系数用于新样本预测，"
        "R² 都可能为负——说明模型比「直接用均值预测」还差。",
    ),
    _c(
        id="r2-m2", concept="r2", dimension="mathematical", kind="numeric", difficulty=3,
        stem="n = 100，解释变量个数 k = 3，R² = 0.5。调整 R² 是多少？（保留三位小数）",
        answer="0.484", tolerance=0.005,
        explanation="调整 R² = 1 − (1 − R²)(n − 1)/(n − k − 1) = 1 − 0.5 × 99/96 ≈ 0.484。"
        "惩罚很小，但方向明确：变量越多、样本越小，惩罚越大。",
    ),
    _c(
        id="r2-m3", concept="r2", dimension="mathematical", kind="choice", difficulty=3,
        stem="面板固定效应模型报告的「组内 R²」衡量的是什么？",
        options=(
            "A. 因变量的总变异中被解释的比例",
            "B. 只针对组内（个体内部随时间变化）那部分变异的解释比例",
            "C. 个体之间差异被解释的比例",
            "D. 与普通 R² 完全相同",
        ),
        answer="B",
        explanation="固定效应先把组间变异吸收掉了，剩下的只有组内变异，所以组内 R² 通常远低于普通 R²。"
        "拿它和横截面回归的 R² 比较是没有意义的。",
    ),
    _c(
        id="r2-a2", concept="r2", dimension="application", kind="choice", difficulty=2,
        stem="模型 A 的因变量是 y，模型 B 的因变量是 ln(y)，能否直接比较两者的 R²？",
        options=(
            "A. 可以，R² 是标准化指标",
            "B. 不能，因变量不同则总平方和不同，R² 不可比",
            "C. 可以，只要样本相同",
            "D. 取绝对值后可以比较",
        ),
        answer="B",
        explanation="R² 的分母是 SST，换了因变量就换了分母，两个 R² 不在同一把尺子上。"
        "要比较得用可比的准则（如 Box-Cox 变换后的似然、或统一的预测误差）。",
        misconception="r2_goodness",
    ),
    _c(
        id="r2-a3", concept="r2", dimension="application", kind="choice", difficulty=2,
        stem="如果目标是「预测新样本的 y」，最该看哪个指标？",
        options=(
            "A. 样本内 R²",
            "B. 样本外预测误差（如 RMSE / MAE），最好用交叉验证估计",
            "C. 调整 R² 越高越好",
            "D. 系数显著性的个数",
        ),
        answer="B",
        explanation="样本内 R² 会奖励过拟合。预测能力必须在没参与估计的数据上评估——"
        "这是样本内 R² 与实际预测表现经常背离的原因。",
        misconception="r2_goodness",
    ),
    _c(
        id="r2-j2", concept="r2", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「R² 只有 0.15，说明这个模型没有价值。」请评价。",
        rubric=(
            RubricPoint("社会科学里低 R² 很常见，不能据此否定模型", ("常见", "正常", "不能", "低")),
            RubricPoint("研究关注的是系数的方向与精度，不是解释了多少方差", ("系数", "方向", "精度", "假设检验")),
            RubricPoint("R² 低也可能因为遗漏变量或测量误差，需具体分析", ("遗漏", "测量误差", "设定")),
        ),
        explanation="预测股票收益的模型 R² 常常低于 0.05，但依然有经济价值。R² 回答的是「拟合了多少」，"
        "而研究问题往往是「这个变量的作用方向和大小」。",
        misconception="r2_goodness",
    ),
    _c(
        id="r2-j3", concept="r2", dimension="judgment", kind="choice", difficulty=3,
        stem="一个模型 R² = 0.85，但所有系数都不显著。最可能的原因是？",
        options=(
            "A. 模型拟合得很好，只是运气差",
            "B. 解释变量之间高度共线，或样本量太小，导致单个系数估不准",
            "C. R² 算错了",
            "D. 因变量没有变异",
        ),
        answer="B",
        explanation="高 R² 加全不显著，是「整体能解释、单个分不清」的典型信号：共线性把信息分散到多个变量上，"
        "或者样本量不足以支撑这么多参数。此时应看联合检验而不是逐个 t 检验。",
        misconception="multicollinearity_drop",
    ),
    # ---------------------------------------------------------------- 异方差补充
    _c(
        id="het-c2", concept="hetero", dimension="conceptual", kind="choice", difficulty=1,
        stem="异方差指的是？",
        options=(
            "A. 解释变量的方差随时间变化",
            "B. 误差项的方差随观测不同而变化（不再是一个常数）",
            "C. 因变量的均值不为零",
            "D. 残差的均值不为零",
        ),
        answer="B",
        explanation="同方差假设是 Var(u_i) = σ²，对所有 i 相同。异方差就是 σ²ᵢ 随 i 变化，"
        "常见于规模差异大的横截面数据（大公司波动天然更大）。",
    ),
    _c(
        id="het-c3", concept="hetero", dimension="conceptual", kind="choice", difficulty=2,
        stem="存在异方差时，OLS 还是 BLUE 吗？",
        options=(
            "A. 是，只要样本够大",
            "B. 不是：仍然无偏，但不再是最小方差，因此不是 BLUE",
            "C. 不是：连无偏性也不成立",
            "D. 是，异方差与 BLUE 无关",
        ),
        answer="B",
        explanation="Gauss-Markov 的有效性依赖同方差。异方差下 OLS 仍无偏、一致，但有效率损失——"
        "此时加权最小二乘（WLS）可能更有效。",
        misconception="hetero_biased",
    ),
    _c(
        id="het-m2", concept="hetero", dimension="mathematical", kind="numeric", difficulty=3,
        stem="White 检验（含交叉项）在 k = 3 个解释变量时的检验自由度是多少？",
        answer="6", tolerance=0.1,
        explanation="辅助回归包含 k 个一次项、k 个平方项和 k(k−1)/2 个交叉项，共 k(k+1)/2 = 3×4/2 = 6 个约束。"
        "自由度就是这些约束的个数。",
    ),
    _c(
        id="het-m3", concept="hetero", dimension="mathematical", kind="choice", difficulty=2,
        stem="HC1 稳健标准误与常规 OLS 标准误的关系是？",
        options=(
            "A. 稳健标准误总是更大",
            "B. 同方差成立时两者接近；异方差下稳健版本才是一致的，常规版本可能严重偏小",
            "C. 稳健标准误总是更小",
            "D. 两者在大样本下必然相等",
        ),
        answer="B",
        explanation="稳健标准误不是「更大」的同义词，只是「不依赖同方差假设」。"
        "同方差时两者都一致；异方差时常规标准误的方向不确定，但通常会低估。",
    ),
    _c(
        id="het-a2", concept="hetero", dimension="application", kind="choice", difficulty=2,
        stem="企业面板数据：既有个体间规模差异带来的异方差，又有同一企业跨年误差相关。优先用哪种标准误？",
        options=(
            "A. 常规标准误",
            "B. 按企业聚类的稳健标准误",
            "C. 只做异方差稳健（HC1）就够了",
            "D. 不需要处理",
        ),
        answer="B",
        explanation="聚类标准误同时容纳「类内相关」和「类间异方差」。只做 HC1 只解决前者的一半——"
        "同一企业相邻年份的误差相关仍会被低估。",
        misconception="cluster_fix",
    ),
    _c(
        id="het-a3", concept="hetero", dimension="application", kind="choice", difficulty=3,
        stem="把因变量取对数，对异方差有什么影响？",
        options=(
            "A. 一定能完全消除异方差",
            "B. 常常能缓解（压缩右偏与量级差异），但必须重新检验，且系数含义变成半弹性",
            "C. 会让异方差更严重",
            "D. 与异方差无关",
        ),
        answer="B",
        explanation="取对数压缩了大值，往往降低方差随规模扩张的程度，但这不是保证。"
        "而且设定一变，系数的解释也变了——不能既享受对数的好处，又按水平值解读系数。",
        misconception="level_regression",
    ),
    _c(
        id="het-j2", concept="hetero", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「存在异方差，所以 OLS 的系数估计是错的。」请评价。",
        rubric=(
            RubricPoint("异方差不影响无偏性与一致性，系数估计本身没有系统性错误", ("无偏", "一致", "不影响系数")),
            RubricPoint("受影响的是标准误、t 值、置信区间，从而影响推断", ("标准误", "推断", "t 值", "置信区间")),
            RubricPoint("正确做法是使用稳健/聚类标准误，必要时用 WLS 提高效率", ("稳健", "聚类", "WLS", "加权")),
        ),
        explanation="「系数错」和「推断错」是两件事。异方差下点估计仍然围绕真值，只是不再最精确，"
        "而 t 检验会系统性地过度拒绝。",
        misconception="hetero_biased",
    ),
    _c(
        id="het-j3", concept="hetero", dimension="judgment", kind="choice", difficulty=2,
        stem="异方差对「预测区间」的影响是？",
        options=(
            "A. 没有影响",
            "B. 预测区间应当随观测不同而不同；用统一的区间会在某些观测上过度自信",
            "C. 预测区间会自动变宽",
            "D. 只有时间序列才需要考虑",
        ),
        answer="B",
        explanation="异方差意味着「不确定性的大小本身依赖于 x」。给大企业和小企业同一个预测区间，"
        "等于假装两者的可预测性相同。",
    ),
    # ---------------------------------------------------------------- 自相关补充
    _c(
        id="ac-c2", concept="autocorr", dimension="conceptual", kind="choice", difficulty=1,
        stem="存在正自相关时，常规 OLS 标准误通常会怎样？",
        options=(
            "A. 被高估，t 值偏小",
            "B. 被低估，t 值虚高，容易把不显著的当成显著",
            "C. 不受影响",
            "D. 变成负数",
        ),
        answer="B",
        explanation="正自相关意味着相邻观测携带重复信息，有效样本量小于名义样本量。"
        "常规公式按独立观测算方差，于是低估标准误、夸大显著性。",
    ),
    _c(
        id="ac-c3", concept="autocorr", dimension="conceptual", kind="choice", difficulty=2,
        stem="Durbin-Watson 统计量的取值范围和「无自相关」的参照点是？",
        options=(
            "A. 取值 −1 到 1，参照点 0",
            "B. 取值 0 到 4，参照点 2",
            "C. 取值 0 到 1，参照点 0.5",
            "D. 取值无界，参照点 1",
        ),
        answer="B",
        explanation="DW ≈ 2(1 − ρ̂)。ρ̂ = 0 时 DW = 2；正自相关使 DW 趋向 0，负自相关趋向 4。"
        "所以「小于 2 是正自相关」要结合具体数值看，1.9 不算问题。",
    ),
    _c(
        id="ac-m2", concept="autocorr", dimension="mathematical", kind="numeric", difficulty=2,
        stem="DW 统计量为 1.2。用 DW ≈ 2(1 − ρ̂) 反推，残差的一阶自相关系数约是多少？",
        answer="0.4", tolerance=0.01,
        explanation="ρ̂ ≈ 1 − DW/2 = 1 − 0.6 = 0.4。中等强度的正自相关，足以让标准误明显低估。",
    ),
    _c(
        id="ac-m3", concept="autocorr", dimension="mathematical", kind="choice", difficulty=3,
        stem="计算 Newey-West（HAC）标准误时，滞后阶数取得过大或过小分别会导致？",
        options=(
            "A. 取大更保守，没有代价",
            "B. 取太小会残留自相关（低估标准误）；取太大会引入噪声、降低检验功效",
            "C. 与结果无关",
            "D. 必须等于样本量",
        ),
        answer="B",
        explanation="滞后阶数是偏差与方差的权衡。常用经验法则如 4(T/100)^(2/9)，"
        "但应报告选择依据并做敏感性检查——结论不应随阶数大幅变化。",
    ),
    _c(
        id="ac-a2", concept="autocorr", dimension="application", kind="choice", difficulty=2,
        stem="面板数据里，同一企业相邻年份的误差明显相关。最直接的处理是？",
        options=(
            "A. 按企业聚类计算标准误",
            "B. 把年份删掉一部分",
            "C. 改用常规标准误",
            "D. 对因变量取对数",
        ),
        answer="A",
        explanation="「同一企业跨期相关」正是聚类要处理的情形：把同一企业的观测视为一簇，"
        "允许簇内任意相关。聚类层级应当选误差相关的最小分组单位。",
        misconception="cluster_fix",
    ),
    _c(
        id="ac-a3", concept="autocorr", dimension="application", kind="choice", difficulty=3,
        stem="已知误差服从 AR(1)，且 ρ 较大。若目标是提高估计效率，可以考虑？",
        options=(
            "A. 只改标准误，系数保持不变",
            "B. 可行广义最小二乘（FGLS / Prais-Winsten），但要说明 ρ 的估计方式与风险",
            "C. 增加更多解释变量",
            "D. 删除自相关严重的年份",
        ),
        answer="B",
        explanation="稳健标准误只修推断，不提高效率。FGLS 利用相关结构能提高效率，代价是"
        "如果 ρ 估错或设定错，标准误可能反而不可靠——实践中常同时报告 OLS+稳健与 FGLS。",
    ),
    _c(
        id="ac-j2", concept="autocorr", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「DW 接近 2，就说明不存在自相关问题了。」请评价。",
        rubric=(
            RubricPoint("DW 只检验一阶自相关，高阶或季节性自相关查不出来", ("一阶", "高阶", "季节")),
            RubricPoint("含滞后因变量的模型里 DW 有偏，不能直接用", ("滞后因变量", "动态", "有偏")),
            RubricPoint("面板/聚类数据应看聚类稳健推断，而不是单一 DW", ("聚类", "面板", "稳健")),
        ),
        explanation="DW 是 1950 年代的单一指标，只针对一阶 AR(1)。现代实践更依赖残差图、"
        "Ljung-Box 检验与聚类稳健标准误。",
    ),
    _c(
        id="ac-j3", concept="autocorr", dimension="judgment", kind="choice", difficulty=2,
        stem="时间序列回归残差呈现很强的正自相关，最可能被忽视的原因是？",
        options=(
            "A. 样本量太小",
            "B. 遗漏了趋势或季节性，残差里留下了系统性成分",
            "C. 因变量单位不对",
            "D. 用了稳健标准误",
        ),
        answer="B",
        explanation="残差自相关常常是「设定错误」的症状，而不是独立的误差问题。"
        "先检查趋势、季节、结构变化，再考虑 HAC 标准误——否则只是把症状压下去。",
    ),
    # ---------------------------------------------------------------- 多重共线性补充
    _c(
        id="mc-c2", concept="multicollinearity", dimension="conceptual", kind="choice", difficulty=1,
        stem="「完全共线」指的是？",
        options=(
            "A. 两个变量高度相关但不等价",
            "B. 某个解释变量可以写成其他解释变量的精确线性组合，设计矩阵不满秩",
            "C. 因变量与解释变量相关",
            "D. 样本量小于变量个数",
        ),
        answer="B",
        explanation="完全共线时 (X'X) 不可逆，系数没有唯一解，软件会报奇异矩阵或自动剔除变量。"
        "「高度相关」只是近似共线，仍可估计但精度差。",
    ),
    _c(
        id="mc-c3", concept="multicollinearity", dimension="conceptual", kind="choice", difficulty=2,
        stem="多重共线性会导致系数估计有偏吗？",
        options=(
            "A. 会，系数会系统性偏离真值",
            "B. 不会导致偏误，但会放大方差、使单个系数难以精确估计",
            "C. 只在样本量大时才有偏",
            "D. 只在时间序列里有影响",
        ),
        answer="B",
        explanation="共线性不违反任何 Gauss-Markov 条件，OLS 仍然无偏。它的问题是「分不清谁在起作用」——"
        "方差膨胀，而不是系统性偏移。这也是「删变量解决共线」危险的原因。",
        misconception="multicollinearity_drop",
    ),
    _c(
        id="mc-m2", concept="multicollinearity", dimension="mathematical", kind="numeric", difficulty=2,
        stem="两个解释变量的相关系数为 0.9。用 VIF = 1/(1 − R²ⱼ) 计算，VIF 约是多少？（保留两位小数）",
        answer="5.26", tolerance=0.05,
        explanation="R²ⱼ = 0.9² = 0.81，VIF = 1/(1 − 0.81) ≈ 5.26。"
        "方差被放大 5 倍多，标准误放大 √5.26 ≈ 2.3 倍。",
    ),
    _c(
        id="mc-m3", concept="multicollinearity", dimension="mathematical", kind="choice", difficulty=3,
        stem="严重共线时，可能出现「每个系数都不显著，但联合检验显著」。原因是？",
        options=(
            "A. 计算错误",
            "B. 共线使信息分散到多个变量上，单个系数估不准；但它们整体对 y 的解释是真实的",
            "C. 联合检验不受共线性影响，所以一定是假阳性",
            "D. 说明因变量有问题",
        ),
        answer="B",
        explanation="F 检验问的是「这组变量整体有没有解释力」，不要求分清是谁。"
        "共线时单个 t 检验功效低，联合检验仍然有效——这时应报告联合检验并说明无法区分个体贡献。",
    ),
    _c(
        id="mc-a2", concept="multicollinearity", dimension="application", kind="choice", difficulty=2,
        stem="加入交互项 x₁×x₂ 后，主效应变得很不显著。最常用的处理是？",
        options=(
            "A. 删掉交互项",
            "B. 对 x₁、x₂ 做中心化（减去均值）再构造交互项，降低与主效应的相关",
            "C. 把交互项平方",
            "D. 增加样本量",
        ),
        answer="B",
        explanation="中心化不改变交互项的系数与显著性，但能显著降低主效应与交互项的相关，"
        "让主效应的解释变成「在均值处的效应」。注意：中心化后的主效应含义变了。",
    ),
    _c(
        id="mc-a3", concept="multicollinearity", dimension="application", kind="choice", difficulty=3,
        stem="面板固定效应模型里，共线性常常来自哪里？",
        options=(
            "A. 个体之间水平差异太大",
            "B. 两个变量的「组内变动」高度同步（例如同时随行业周期起伏）",
            "C. 因变量不随时间变化",
            "D. 样本不是随机抽取的",
        ),
        answer="B",
        explanation="固定效应只保留组内变异，因此共线性由「去均值后的相关」决定。"
        "两个变量水平上相关度一般，但组内同步变动很强时，FE 里依然会严重共线。",
    ),
    _c(
        id="mc-j2", concept="multicollinearity", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「VIF 超过 10 就必须删变量。」请评价。",
        rubric=(
            RubricPoint("共线性不导致偏误，删变量才可能引入遗漏变量偏误", ("偏误", "遗漏", "无偏")),
            RubricPoint("VIF 阈值是经验规则，取决于研究目的（预测还是估计单个系数）", ("经验", "阈值", "目的", "预测")),
            RubricPoint("更好的做法是合并变量、改变识别来源、增大样本，或说明无法区分个体效应", ("合并", "识别", "样本", "说明")),
        ),
        explanation="VIF = 10 对应标准误放大 3 倍多，对某些研究可以接受，对另一些则不行。"
        "阈值不是物理常数；关键是能否说清「这两个变量本来就是一回事」。",
        misconception="multicollinearity_drop",
    ),
    _c(
        id="mc-j3", concept="multicollinearity", dimension="judgment", kind="choice", difficulty=2,
        stem="如果模型只用于预测，且未来的共线结构与样本期相同，共线性是否致命？",
        options=(
            "A. 是，必须先把共线性处理掉",
            "B. 不致命：预测值仍然可靠，只是无法解释单个系数",
            "C. 会让预测完全失效",
            "D. 取决于因变量是否取对数",
        ),
        answer="B",
        explanation="共线性伤害的是「系数解释」，不是「整体拟合与预测」。"
        "所以研究目的决定了它是不是问题——这也是为什么不能机械套用 VIF 阈值。",
    ),
    # ---------------------------------------------------------------- 内生性补充
    _c(
        id="end-c2", concept="endogeneity", dimension="conceptual", kind="choice", difficulty=1,
        stem="内生性在数学上的定义是？",
        options=(
            "A. 解释变量之间高度相关",
            "B. 解释变量与误差项相关，即 Cov(x, u) ≠ 0",
            "C. 因变量由模型内部决定",
            "D. 样本量不足",
        ),
        answer="B",
        explanation="「内生」指的是变量由模型内部同时决定，表现为与误差项相关。"
        "它与共线性是两件不同的事：共线性伤精度，内生性伤一致性。",
    ),
    _c(
        id="end-c3", concept="endogeneity", dimension="conceptual", kind="choice", difficulty=2,
        stem="下面哪一项**不是**内生性的典型来源？",
        options=(
            "A. 遗漏变量",
            "B. 反向因果",
            "C. 测量误差",
            "D. 样本量不足",
        ),
        answer="D",
        explanation="内生性的三大来源是遗漏变量、反向因果（联立性）、测量误差。"
        "样本量不足只影响精度，不会让估计系统性偏离真值。",
    ),
    _c(
        id="end-m2", concept="endogeneity", dimension="mathematical", kind="numeric", difficulty=3,
        stem="真实 β = 1，Var(x) = 2，Cov(x, u) = 0.5。OLS 的概率极限 plim β̂ = β + Cov(x,u)/Var(x) 是多少？",
        answer="1.25", tolerance=0.01,
        explanation="1 + 0.5/2 = 1.25，向上偏 25%。偏误大小取决于「协方差相对于 x 方差有多大」——"
        "所以样本量再大也不会消失。",
    ),
    _c(
        id="end-m3", concept="endogeneity", dimension="mathematical", kind="choice", difficulty=3,
        stem="解释变量存在经典测量误差（观测值 = 真值 + 白噪声）时，OLS 系数会？",
        options=(
            "A. 向远离 0 的方向偏（放大）",
            "B. 向 0 的方向偏（衰减偏误）",
            "C. 完全无偏",
            "D. 符号翻转",
        ),
        answer="B",
        explanation="测量误差让观测到的 x 与误差项相关，产生「衰减偏误」：系数被拉向 0，"
        "显著性下降。这也是为什么测量误差常被误读成「没有效应」。",
        misconception="pvalue_null",
    ),
    _c(
        id="end-a2", concept="endogeneity", dimension="application", kind="choice", difficulty=2,
        stem="企业固定效应能处理哪一类内生性？",
        options=(
            "A. 所有内生性",
            "B. 只处理「不随时间变化的个体特征」这一类遗漏变量",
            "C. 只处理反向因果",
            "D. 只处理测量误差",
        ),
        answer="B",
        explanation="固定效应吸收不随时间变的异质性（如企业文化、地理位置）。"
        "对时变遗漏变量、反向因果、测量误差都无能为力——这是它最常被高估的地方。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="end-a3", concept="endogeneity", dimension="application", kind="choice", difficulty=3,
        stem="你怀疑存在内生性，但找不到可信的工具变量。最诚实的做法是？",
        options=(
            "A. 假装没有内生性，直接报告 OLS 并下因果结论",
            "B. 报告 OLS 结果，明确说明识别边界（只能说条件相关），并讨论偏误的可能方向",
            "C. 随便找一个相关变量当工具变量",
            "D. 把不显著的变量都删掉再看",
        ),
        answer="B",
        explanation="承认边界比假装识别更专业。若能论证偏误方向（例如能力不可观测且正向），"
        "还能说明「真实效应可能更大/更小」——这本身就是有价值的信息。",
        misconception="correlation_causal",
    ),
    _c(
        id="end-j2", concept="endogeneity", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「没做 IV 的研究没有价值，必须做 IV 才能发表。」请评价。",
        rubric=(
            RubricPoint("研究价值取决于问题与识别的诚实程度，不是方法标签", ("价值", "问题", "诚实", "识别")),
            RubricPoint("弱工具变量的 IV 偏误可能比 OLS 更大", ("弱工具", "偏误", "更大", "F 值")),
            RubricPoint("描述性/相关性研究同样重要，关键是措辞与结论边界匹配", ("描述", "相关", "边界", "措辞")),
        ),
        explanation="IV 不是「更高级」的同义词。工具变量很弱时，IV 的偏误和方差都可能比 OLS 更糟。"
        "方法要匹配问题与数据，而不是匹配审稿人的偏好。",
    ),
    _c(
        id="end-j3", concept="endogeneity", dimension="judgment", kind="choice", difficulty=3,
        stem="一阶段 F 统计量只有 2.1 时，IV 估计与 OLS 相比？",
        options=(
            "A. IV 一定更接近真值",
            "B. 弱工具下 IV 在小样本中偏误可能更大、方差更大，分布也不近似正态",
            "C. 两者完全相同",
            "D. IV 是无偏的，所以更好",
        ),
        answer="B",
        explanation="IV 的一致性依赖工具强度。弱工具时「分母接近 0」，估计对数据扰动极其敏感，"
        "偏误方向甚至可能与 OLS 一致——所以不能只看「用了 IV」就认为更可信。",
    ),
    # ---------------------------------------------------------------- 固定效应补充
    _c(
        id="fe-c2", concept="fe", dimension="conceptual", kind="choice", difficulty=1,
        stem="固定效应是通过什么方式「控制」个体异质性的？",
        options=(
            "A. 把个体特征作为控制变量加进回归",
            "B. 每个观测减去该个体的组内均值（等价于加个体虚拟变量）",
            "C. 删除个体之间差异大的观测",
            "D. 用个体特征对因变量加权",
        ),
        answer="B",
        explanation="组内去均值与「加一组个体虚拟变量」（LSDV）在系数上完全等价，"
        "只是去均值不必为每个个体估一个参数。这也是为什么时不变变量会被吸收。",
    ),
    _c(
        id="fe-c3", concept="fe", dimension="conceptual", kind="choice", difficulty=2,
        stem="在个体固定效应之外再加上时间固定效应（双向 FE），额外吸收了什​么？",
        options=(
            "A. 个体的规模差异",
            "B. 所有个体共同面对的时间冲击（宏观行情、政策年份效应）",
            "C. 变量之间的共线性",
            "D. 测量误差",
        ),
        answer="B",
        explanation="时间固定效应吸收「同一年所有个体共同的变化」，例如金融危机、全国性政策。"
        "代价是任何只在时间维度变化的变量也会被吸收，且会消耗 T−1 个自由度。",
    ),
    _c(
        id="fe-m2", concept="fe", dimension="mathematical", kind="numeric", difficulty=3,
        stem="60 家企业、8 年、2 个时变解释变量，做双向固定效应（个体 + 时间）。残差自由度是多少？",
        answer="411", tolerance=0.5,
        explanation="df = NT − N − (T−1) − k = 480 − 60 − 7 − 2 = 411。"
        "双向 FE 比单向多消耗 T−1 个自由度——时间维度越长，代价越大。",
    ),
    _c(
        id="fe-m3", concept="fe", dimension="mathematical", kind="choice", difficulty=2,
        stem="「组内去均值」与「加个体虚拟变量（LSDV）」的关系是？",
        options=(
            "A. 两者估计的斜率系数相同，只是计算方式不同",
            "B. LSDV 会得到不同的斜率",
            "C. 去均值无法处理不平衡面板",
            "D. LSDV 不能估计标准误",
        ),
        answer="A",
        explanation="Frisch-Waugh-Lovell 定理保证两者斜率一致。LSDV 会额外报告每个个体的截距，"
        "在个体数很多时计算量大，所以实践中用去均值。",
    ),
    _c(
        id="fe-a2", concept="fe", dimension="application", kind="choice", difficulty=2,
        stem="核心解释变量的组内变异只占总变异的 3%，你却坚持用固定效应。最可能的后果是？",
        options=(
            "A. 系数会有严重偏误",
            "B. 系数标准误很大、几乎不可能显著，因为可用信息太少",
            "C. 模型无法收敛",
            "D. R² 会变成负数",
        ),
        answer="B",
        explanation="固定效应只用组内变异。组内占比 3% 意味着丢掉 97% 的信息，"
        "精度大幅下降。这时应该考虑：变量是否本就该在组间层面识别（用 RE 或组间估计）。",
    ),
    _c(
        id="fe-a3", concept="fe", dimension="application", kind="choice", difficulty=3,
        stem="短面板（T = 5）且因变量持续性很强，模型里又放了滞后因变量。最需要担心的是？",
        options=(
            "A. 异方差",
            "B. Nickell 偏误：固定效应与滞后因变量在短面板下会导致系数向下偏",
            "C. 多重共线性",
            "D. 单位根",
        ),
        answer="B",
        explanation="去均值会把滞后项与误差项人为关联起来，T 越小偏误越大。"
        "这类动态面板通常用 Arellano-Bond 类 GMM，并报告工具变量有效性检验。",
    ),
    _c(
        id="fe-j2", concept="fe", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「加了固定效应，遗漏变量问题就都解决了。」请评价。",
        rubric=(
            RubricPoint("固定效应只吸收不随时间变化的个体特征", ("不随时间", "时不变", "个体特征")),
            RubricPoint("随时间变化的遗漏变量、反向因果、测量误差依然存在", ("时变", "反向因果", "测量误差")),
            RubricPoint("还可能引入新问题：吸收时不变变量、加剧共线性、动态面板偏误", ("吸收", "共线", "Nickell", "偏误")),
        ),
        explanation="固定效应解决的是「个体固定特征」这一类混杂，这是它唯一的适用范围。"
        "把它当成万能药，会把「相关性」误当成「因果」。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="fe-j3", concept="fe", dimension="judgment", kind="choice", difficulty=2,
        stem="固定效应模型的组内 R² 只有 0.08，而混合 OLS 的 R² 有 0.45。这说明了什么？",
        options=(
            "A. 固定效应模型估错了",
            "B. 大部分变异来自个体之间，被固定效应吸收掉了；组内 R² 低是正常的",
            "C. 应该改用混合 OLS",
            "D. 因变量有问题",
        ),
        answer="B",
        explanation="两个 R² 的分母不同：混合 OLS 的分母包含组间变异，FE 的分母只剩组内变异。"
        "直接比较会误判——这也说明报告 R² 时必须说明是哪一个。",
        misconception="r2_goodness",
    ),
    # ---------------------------------------------------------------- 随机效应补充
    _c(
        id="re-c2", concept="re", dimension="conceptual", kind="choice", difficulty=1,
        stem="随机效应估计量在计算上可以理解为？",
        options=(
            "A. 完全不做任何变换的 OLS",
            "B. 一种「部分去均值」的广义最小二乘：按个体效应方差占比决定去均值程度",
            "C. 只使用组间均值的回归",
            "D. 先差分再回归",
        ),
        answer="B",
        explanation="RE 的去均值系数 θ 介于 0（混合 OLS）和 1（固定效应）之间。"
        "个体效应方差越大、T 越大，θ 越接近 1，RE 越接近 FE。",
    ),
    _c(
        id="re-c3", concept="re", dimension="conceptual", kind="choice", difficulty=2,
        stem="在 FE 与 RE 之间做选择，核心判断依据是？",
        options=(
            "A. 哪个 R² 更高",
            "B. 个体效应是否可能与解释变量相关；以及核心变量是否随时间变化",
            "C. 哪个模型跑得更快",
            "D. 样本量大小",
        ),
        answer="B",
        explanation="两个维度：假设是否成立（用 Mundlak/Hausman 检验）、以及研究问题是否需要时不变变量。"
        "如果核心变量不随时间变，FE 根本估不出来，讨论「哪个更有效」没有意义。",
    ),
    _c(
        id="re-m2", concept="re", dimension="mathematical", kind="numeric", difficulty=3,
        stem="60 家企业、8 年、2 个解释变量，做随机效应估计。残差自由度大约是多少？",
        answer="477", tolerance=0.5,
        explanation="RE 不为每个个体估一个截距，所以 df ≈ NT − k − 1 = 480 − 2 − 1 = 477。"
        "相比 FE 的 418，RE 省下了 N−1 个自由度——这就是「更有效」的来源。",
    ),
    _c(
        id="re-m3", concept="re", dimension="mathematical", kind="choice", difficulty=2,
        stem="随机效应模型把误差分解为哪两部分？",
        options=(
            "A. 系统性误差与随机误差",
            "B. 个体效应 u_i（不随时间变）与特异性误差 e_it",
            "C. 组内误差与组间误差的算术平均",
            "D. 测量误差与遗漏变量",
        ),
        answer="B",
        explanation="复合误差 = u_i + e_it。RE 假设 u_i 与解释变量不相关、且与 e_it 独立。"
        "「个体效应」在这里被当作随机抽取的，而不是待估参数——这正是它与 FE 的根本区别。",
    ),
    _c(
        id="re-a2", concept="re", dimension="application", kind="choice", difficulty=2,
        stem="面板基本平衡、个体效应与所有解释变量都不相关、核心变量随时间变化。最优选择是？",
        options=(
            "A. 固定效应，因为它最稳妥",
            "B. 随机效应，因为假设成立时它更有效，且能同时利用组内与组间信息",
            "C. 混合 OLS",
            "D. 差分 GMM",
        ),
        answer="B",
        explanation="「稳妥」不等于「最优」。假设成立时用 FE 会白白丢掉组间信息，标准误更大。"
        "当然要先做 Mundlak/Hausman 检验来支持这个假设。",
    ),
    _c(
        id="re-a3", concept="re", dimension="application", kind="choice", difficulty=3,
        stem="Mundlak 检验（相关随机效应检验）的做法是？",
        options=(
            "A. 比较 FE 与 RE 的 R²",
            "B. 在 RE 模型中加入各解释变量的组内均值，检验这些均值项是否联合为零",
            "C. 对残差做正态性检验",
            "D. 比较两个模型的样本量",
        ),
        answer="B",
        explanation="组均值项捕捉了「个体效应与 x 的相关」。若联合检验不显著，说明相关性可忽略，RE 可用。"
        "它比 Hausman 更稳健——Hausman 在方差差非正定时会失效。",
    ),
    _c(
        id="re-j2", concept="re", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「Hausman 检验不显著，就证明应该用随机效应。」请评价。",
        rubric=(
            RubricPoint("不显著只是「没有证据拒绝」，不等于假设成立", ("没有证据", "不能拒绝", "不等于")),
            RubricPoint("检验功效低时（样本小、组内变异小）容易得到不显著", ("功效", "样本", "变异")),
            RubricPoint("应结合 Mundlak 检验、研究问题与变量是否时变综合判断", ("Mundlak", "研究问题", "时变")),
        ),
        explanation="「检验不显著所以假设成立」是典型的把「无证据」当「证据」。"
        "更稳的做法是报告两种模型，并说明结论是否依赖于模型选择。",
    ),
    _c(
        id="re-j3", concept="re", dimension="judgment", kind="choice", difficulty=2,
        stem="随机效应相对固定效应的一个实质优势是？",
        options=(
            "A. 它总能得到更小的标准误",
            "B. 它可以估计不随时间变化的变量（如所在省份、行业）的系数",
            "C. 它不需要任何假设",
            "D. 它不受样本量影响",
        ),
        answer="B",
        explanation="FE 会吸收所有时不变变量，RE 不会。如果研究问题本身就是「省份差异」「行业差异」，"
        "那 FE 从设定上就无法回答——这不是效率问题，而是可识别性问题。",
        misconception="fe_endogeneity",
    ),
    # ---------------------------------------------------------------- 面板数据补充
    _c(
        id="pan-c2", concept="panel", dimension="conceptual", kind="choice", difficulty=1,
        stem="「平衡面板」指的是？",
        options=(
            "A. 每个个体的观测期数相同",
            "B. 样本量足够大",
            "C. 每个变量的缺失率都相同",
            "D. 个体数与时期数相等",
        ),
        answer="A",
        explanation="平衡面板是每个个体都有完整的 T 期观测。非平衡本身不是错误，"
        "但如果缺失与因变量相关（企业退出），就会带来选择性偏误。",
    ),
    _c(
        id="pan-c3", concept="panel", dimension="conceptual", kind="choice", difficulty=2,
        stem="「短面板」（N 大 T 小）与「长面板」（T 大）在方法上的主要差别是？",
        options=(
            "A. 没有差别",
            "B. 短面板依赖个体数的大样本性质；长面板还要处理序列相关与非平稳",
            "C. 短面板不能用固定效应",
            "D. 长面板不能用聚类标准误",
        ),
        answer="B",
        explanation="企业财务面板通常是短面板（N 几千、T 十几年），渐近性质来自 N。"
        "宏观面板 T 可能上百，此时单位根、协整、结构变化都必须处理。",
    ),
    _c(
        id="pan-m2", concept="panel", dimension="mathematical", kind="numeric", difficulty=2,
        stem="60 家企业、8 年的平衡面板，改用一阶差分模型（对每个个体相邻年份相减）。可用观测数是多少？",
        answer="420", tolerance=0.5,
        explanation="每个个体 8 期产生 7 个差分，60 × 7 = 420。差分吃掉了每个个体的第一年——"
        "T 越小，损失比例越大（T=2 时损失一半）。",
    ),
    _c(
        id="pan-m3", concept="panel", dimension="mathematical", kind="choice", difficulty=2,
        stem="企业面板回归要按什么层级聚类，才是通常正确的选择？",
        options=(
            "A. 按年份聚类，因为年份少",
            "B. 按企业聚类，因为同一企业的误差最可能相关",
            "C. 不需要聚类",
            "D. 按行业聚类一定更好",
        ),
        answer="B",
        explanation="聚类层级应当选「误差相关的最小分组单位」。同一企业跨年相关最强，所以按企业聚类。"
        "行业层面相关也存在，但聚类数往往太少（见前面关于 8 个省份的题）。",
    ),
    _c(
        id="pan-a2", concept="panel", dimension="application", kind="choice", difficulty=3,
        stem="非平衡面板中，经营不善的企业更早退出样本。这会带来什么问题？",
        options=(
            "A. 只是样本量变小，没有其他影响",
            "B. 选择性 attrition：退出与结果相关，估计可能有偏",
            "C. 只会让 R² 变低",
            "D. 会让固定效应失效",
        ),
        answer="B",
        explanation="「谁留下来」本身是被选择的结果。如果退出与因变量相关，剩下的样本就不能代表总体。"
        "至少要报告退出率、比较退出与留存企业的特征差异。",
        misconception="dropna_ok",
    ),
    _c(
        id="pan-a3", concept="panel", dimension="application", kind="choice", difficulty=2,
        stem="想控制「共同的时间趋势」，加时间固定效应和加一个线性时间趋势，区别是？",
        options=(
            "A. 两者完全等价",
            "B. 时间趋势假设各年影响按固定斜率线性累积；时间固定效应允许每一年不同，更灵活",
            "C. 时间固定效应不能与个体效应同时使用",
            "D. 时间趋势会吸收所有解释变量",
        ),
        answer="B",
        explanation="线性趋势只用一个参数，强假设；时间固定效应用 T−1 个参数，能吸收任何形式的共同冲击。"
        "代价是自由度，且会吸收掉只在时间维度变化的变量。",
    ),
    _c(
        id="pan-j2", concept="panel", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「只要有面板数据，就能识别因果。」请评价。",
        rubric=(
            RubricPoint("面板只能控制不随时间变化的个体特征", ("不随时间", "个体特征", "时不变")),
            RubricPoint("时变遗漏变量与反向因果仍然存在，需要额外识别策略", ("时变", "反向因果", "识别")),
            RubricPoint("面板还带来新问题：序列相关、非平衡、动态偏误", ("序列相关", "非平衡", "偏误")),
        ),
        explanation="面板的价值是「能控制一类特定的混杂」，不是「能识别因果」。"
        "把面板当因果许可证，是应用研究里最常见的越界。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="pan-j3", concept="panel", dimension="judgment", kind="choice", difficulty=2,
        stem="把 60 家企业 × 8 年当成 480 个独立观测来做横截面回归，最主要的错误是？",
        options=(
            "A. 样本量算错了",
            "B. 忽略了同一企业跨年的误差相关，标准误被严重低估",
            "C. 因变量单位不对",
            "D. 无法计算 R²",
        ),
        answer="B",
        explanation="480 条观测背后只有 60 个独立单位。按 480 算标准误，等于假装有 8 倍的独立信息，"
        "t 值会被系统性放大——这是「面板当截面用」最典型的后果。",
        misconception="cluster_fix",
    ),
    # ---------------------------------------------------------------- 工具变量补充
    _c(
        id="iv-c2", concept="iv", dimension="conceptual", kind="choice", difficulty=1,
        stem="两阶段最小二乘（2SLS）的两个阶段分别在做什么？",
        options=(
            "A. 先估 y 对 z，再估 y 对 x",
            "B. 第一阶段用工具变量预测内生 x；第二阶段用预测值替代 x 去估 y",
            "C. 先做差分，再做固定效应",
            "D. 先检验单位根，再回归",
        ),
        answer="B",
        explanation="第一阶段把内生 x 拆成「能被 z 解释的部分」和「残差」，第二阶段只用前一部分。"
        "这样 x 中与误差相关的部分被剔除了。",
    ),
    _c(
        id="iv-c3", concept="iv", dimension="conceptual", kind="choice", difficulty=2,
        stem="「排除性限制」说的是？",
        options=(
            "A. 工具变量与内生变量不相关",
            "B. 工具变量只能通过内生变量影响结果，不能有直接影响 y 的其他渠道",
            "C. 工具变量必须与因变量无关",
            "D. 工具变量必须是外生给定的政策变量",
        ),
        answer="B",
        explanation="相关性可以检验，排除性限制不能直接检验——只能靠制度背景与机制论证。"
        "这是 IV 最脆弱的地方，也是审稿最常攻击的点。",
    ),
    _c(
        id="iv-m2", concept="iv", dimension="mathematical", kind="numeric", difficulty=3,
        stem="简化式（z 对 y）系数为 0.24，第一阶段（z 对 x）系数为 0.6。Wald 型 IV 估计是多少？",
        answer="0.4", tolerance=0.01,
        explanation="0.24 / 0.6 = 0.4。IV 就是「总效应 ÷ 工具对内生变量的推动力」，"
        "分母越小，估计越不稳定——这就是弱工具的数学来源。",
    ),
    _c(
        id="iv-m3", concept="iv", dimension="mathematical", kind="choice", difficulty=3,
        stem="有 3 个工具变量、1 个内生变量时，过度识别检验（Sargan / Hansen J）的自由度是？",
        options=(
            "A. 1",
            "B. 2",
            "C. 3",
            "D. 4",
        ),
        answer="B",
        explanation="自由度 = 工具数 − 内生变量数 = 3 − 1 = 2。恰好识别（相等）时无法检验，"
        "因为模型刚好用完所有矩条件。",
    ),
    _c(
        id="iv-a2", concept="iv", dimension="application", kind="choice", difficulty=3,
        stem="工具变量外生但很弱（一阶段 F = 4）。除了报告弱工具，还可以怎么做推断？",
        options=(
            "A. 直接用 2SLS 的 t 值即可",
            "B. 用对弱工具稳健的推断，如 Anderson-Rubin 置信区间",
            "C. 换一个与 y 高度相关的变量当工具",
            "D. 增加样本量就能解决",
        ),
        answer="B",
        explanation="弱工具下 2SLS 的常规标准误严重失真，AR 置信区间在弱工具下仍然有效。"
        "C 是错的：与 y 相关恰恰违反排除性限制。",
    ),
    _c(
        id="iv-a3", concept="iv", dimension="application", kind="choice", difficulty=3,
        stem="手上有 3 个候选工具变量，最稳妥的报告方式是？",
        options=(
            "A. 只报结果最显著的那个",
            "B. 报告一阶段强度、过度识别检验，并展示结论对工具组合不敏感",
            "C. 把三个都放进模型，越多越好",
            "D. 只用第一个，其余不提",
        ),
        answer="B",
        explanation="「挑显著的报」等于用数据选模型。稳健做法是把所有合理组合的结果都展示出来——"
        "结论随工具选择大幅变化，本身就说明识别不可信。",
        misconception="p_hacking",
    ),
    _c(
        id="iv-j2", concept="iv", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「只要用了工具变量，就可以下因果结论了。」请评价。",
        rubric=(
            RubricPoint("因果解释依赖排除性限制成立，而它无法直接检验", ("排除性", "外生", "无法检验")),
            RubricPoint("弱工具会让估计偏误大、推断失真", ("弱工具", "偏误", "F 值")),
            RubricPoint("IV 估计的是局部平均处理效应（LATE），只对受工具影响的那部分样本成立", ("LATE", "局部", "依从者")),
        ),
        explanation="「用了 IV」只是换了一种估计量，不是拿到了因果许可证。"
        "排除性限制是否成立、工具是否够强、结论适用于谁，三件事都要交代。",
    ),
    _c(
        id="iv-j3", concept="iv", dimension="judgment", kind="choice", difficulty=3,
        stem="IV 估计的解释范围与 OLS 相比，通常？",
        options=(
            "A. 完全相同，都是全样本平均效应",
            "B. 更窄：通常是「受工具影响的那部分样本」（依从者）的局部平均效应",
            "C. 更宽：可以外推到所有人群",
            "D. 无法解释",
        ),
        answer="B",
        explanation="LATE 只描述被工具「推动」的那部分人。例如用「是否附近有大学」当教育的工具，"
        "估出的是「因距离近而多读书的人」的回报，不是所有人的回报。",
    ),
    # ---------------------------------------------------------------- DID 补充
    _c(
        id="did-c2", concept="did", dimension="conceptual", kind="choice", difficulty=1,
        stem="在回归形式里，DID 的估计量对应哪个系数？",
        options=(
            "A. 处理组虚拟变量的系数",
            "B. 时间虚拟变量的系数",
            "C. 处理组 × 时间（treat × post）交互项的系数",
            "D. 常数项",
        ),
        answer="C",
        explanation="交互项系数 = (处理组前后变化) − (对照组前后变化)。"
        "两个主效应分别吸收组别固定差异与共同时间趋势，交互项才是政策效应。",
    ),
    _c(
        id="did-c3", concept="did", dimension="conceptual", kind="choice", difficulty=2,
        stem="平行趋势假设的确切含义是？",
        options=(
            "A. 处理组与对照组在政策前的水平相同",
            "B. 如果没有政策，两组的结果变量会沿相同趋势变化",
            "C. 两组的样本量相同",
            "D. 政策后两组趋势必须相同",
        ),
        answer="B",
        explanation="关键在于「反事实趋势可比」，不是「水平相同」。水平差异会被差分消掉，"
        "趋势差异不会——这也是为什么事件研究图要重点看政策前。",
    ),
    _c(
        id="did-m2", concept="did", dimension="mathematical", kind="numeric", difficulty=2,
        stem="处理组：政策前 9、政策后 12；对照组：政策前 6、政策后 7。DID 估计值是多少？",
        answer="2", tolerance=0.01,
        explanation="(12 − 9) − (7 − 6) = 3 − 1 = 2。处理组涨了 3，但对照组本来就会涨 1，"
        "所以政策效应是 2。",
    ),
    _c(
        id="did-m3", concept="did", dimension="mathematical", kind="choice", difficulty=3,
        stem="用「个体固定效应 + 时间固定效应」的 TWFE 模型做 DID 时，政策效应由哪个系数给出？",
        options=(
            "A. 个体固定效应的均值",
            "B. 处理状态变量 D_it（该个体该期是否受政策影响）的系数",
            "C. 时间固定效应的方差",
            "D. R² 的变化量",
        ),
        answer="B",
        explanation="在双向固定效应里，D_it 等价于 treat × post 交互项。注意：只有在「同一时点统一处理」"
        "且处理效应同质时，这个系数才等于干净的 DID 估计。",
    ),
    _c(
        id="did-a2", concept="did", dimension="application", kind="choice", difficulty=3,
        stem="政策在不同年份分批实施（交错处理），直接用双向固定效应 DID 可能有什么问题？",
        options=(
            "A. 没有问题，TWFE 总是对的",
            "B. 已处理单位会被当作对照，产生负权重与偏误，可考虑 Callaway–Sant'Anna 等估计量",
            "C. 只能删掉后处理的样本",
            "D. 必须改用 OLS",
        ),
        answer="B",
        explanation="在交错处理下，TWFE 会把「早处理的组」当「晚处理组的对照」，如果处理效应随时间变化，"
        "就会产生负权重甚至符号反转。这是近几年 DID 文献的核心问题。",
    ),
    _c(
        id="did-a3", concept="did", dimension="application", kind="choice", difficulty=3,
        stem="处理组只有 3 个省，对照组有 25 个省。推断上最需要额外注意的是？",
        options=(
            "A. 不需要注意，聚类标准误即可",
            "B. 处理组太少时渐近推断不可靠，可用随机化推断/安慰剂检验补充",
            "C. 应该把处理组删到 1 个",
            "D. 改用 R² 判断显著性",
        ),
        answer="B",
        explanation="聚类数很少时（尤其处理组少），聚类标准误本身不可靠。"
        "把处理分配随机重排很多次、看真实估计在安慰剂分布中的位置，是更稳的推断方式。",
    ),
    _c(
        id="did-j2", concept="did", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「DID 估计显著，就说明政策有效。」请评价。",
        rubric=(
            RubricPoint("平行趋势是前提，需用事件研究图展示政策前趋势", ("平行趋势", "事件研究", "前趋势")),
            RubricPoint("需排除同期其他冲击与预期效应", ("同期", "其他政策", "预期", "混淆")),
            RubricPoint("还要考虑溢出效应（SUTVA）与处理效应异质性", ("溢出", "SUTVA", "异质")),
        ),
        explanation="显著只是「差异存在」，是不是政策造成的，要靠平行趋势、同期冲击排除、溢出效应讨论来支撑。"
        "这些都不做，DID 只是一个更复杂的前后比较。",
    ),
    _c(
        id="did-j3", concept="did", dimension="judgment", kind="choice", difficulty=2,
        stem="政策只在一个城市实施，但邻近城市的企业也受到影响。这违反了什么假设？",
        options=(
            "A. 平行趋势",
            "B. SUTVA（个体处理稳定性）：对照组的結果不应受处理影响",
            "C. 随机抽样",
            "D. 同方差",
        ),
        answer="B",
        explanation="溢出效应会污染对照组，使「反事实」不再是干净的反事实。"
        "处理方式：剔除受影响区域、或改用距离/强度设计来刻画溢出。",
    ),
    # ---------------------------------------------------------------- 单位根补充
    _c(
        id="ur-c2", concept="unitroot", dimension="conceptual", kind="choice", difficulty=1,
        stem="随机游走 y_t = y_{t−1} + e_t 的统计性质是？",
        options=(
            "A. 平稳，围绕固定均值波动",
            "B. 非平稳：方差随时间线性增长，冲击永久留存",
            "C. 方差恒定但均值漂移",
            "D. 一定是确定性的趋势",
        ),
        answer="B",
        explanation="随机游走是单位根过程的典型例子：Var(y_t) = tσ² 随 t 增长，"
        "所以它没有可回归的固定均值——这正是不能直接做水平回归的原因。",
    ),
    _c(
        id="ur-c3", concept="unitroot", dimension="conceptual", kind="choice", difficulty=2,
        stem="「差分平稳」（I(1)）与「趋势平稳」的区别是？",
        options=(
            "A. 两者完全一样",
            "B. 差分平稳需要差分后才平稳；趋势平稳去掉确定性趋势后就平稳，冲击是暂时性的",
            "C. 趋势平稳不能做回归",
            "D. 差分平稳不需要检验",
        ),
        answer="B",
        explanation="两者的处理方式不同：I(1) 通常差分；趋势平稳应当在回归里加入趋势项，"
        "直接差分反而会人为制造负自相关、丢掉长期信息。",
    ),
    _c(
        id="ur-m2", concept="unitroot", dimension="mathematical", kind="numeric", difficulty=3,
        stem="AR(1) 过程的自回归系数为 0.8。冲击的半衰期约是多少期？（保留一位小数）",
        answer="3.1", tolerance=0.15,
        explanation="半衰期 = ln(0.5)/ln(0.8) ≈ 3.1 期。系数越接近 1，半衰期越长；"
        "等于 1 时半衰期无穷大——冲击永不衰减，这就是单位根。",
    ),
    _c(
        id="ur-m3", concept="unitroot", dimension="mathematical", kind="choice", difficulty=3,
        stem="「协整」的含义是？",
        options=(
            "A. 两个序列都平稳",
            "B. 两个 I(1) 序列的某个线性组合是 I(0)（平稳）",
            "C. 两个序列的相关系数大于 0.9",
            "D. 两个序列的方差相等",
        ),
        answer="B",
        explanation="协整意味着存在长期均衡关系：各自都会漂移，但彼此不会越走越远。"
        "这时水平回归不是伪回归，残差应当平稳——这也是协整检验的做法。",
    ),
    _c(
        id="ur-a2", concept="unitroot", dimension="application", kind="choice", difficulty=2,
        stem="两个 I(1) 序列，协整检验拒绝了「无协整」。接下来最合适的模型是？",
        options=(
            "A. 直接差分后做回归",
            "B. 误差修正模型（ECM）：同时刻画长期均衡与短期调整",
            "C. 加时间趋势的 OLS",
            "D. 固定效应模型",
        ),
        answer="B",
        explanation="存在协整时，差分模型会丢掉长期关系。ECM 把「长期水平关系」和「短期偏离的调整速度」"
        "放在同一个模型里，是协整场景的标准做法。",
    ),
    _c(
        id="ur-a3", concept="unitroot", dimension="application", kind="choice", difficulty=3,
        stem="序列在样本中期发生过一次明显的结构突变（如汇率制度改革）。ADF 检验会怎样？",
        options=(
            "A. 不受影响",
            "B. 偏向于不拒绝单位根（功效下降），可能把趋势突变误判为单位根",
            "C. 一定拒绝单位根",
            "D. 检验统计量变成负数",
        ),
        answer="B",
        explanation="结构突变会让 ADF 把「一次性的水平跳跃」误读成「持续的随机漂移」。"
        "应当用允许突变的检验（Zivot-Andrews 等），或先确认突变时点再分段处理。",
    ),
    _c(
        id="ur-j2", concept="unitroot", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「单位根检验不显著，就说明序列有单位根。」请评价。",
        rubric=(
            RubricPoint("不显著只是不能拒绝，不等于证明存在单位根", ("不能拒绝", "不等于", "没有证据")),
            RubricPoint("单位根检验功效低，尤其在小样本与近单位根情形", ("功效", "小样本", "近单位根")),
            RubricPoint("应结合多个检验、图形与理论判断，并做稳健性对照", ("多个检验", "图形", "稳健")),
        ),
        explanation="ADF 的原假设是「有单位根」，不拒绝只说明数据没提供足够证据。"
        "近单位根（ρ = 0.98）在有限样本里几乎无法与单位根区分——这时要报告两种设定下的结果。",
    ),
    _c(
        id="ur-j3", concept="unitroot", dimension="judgment", kind="choice", difficulty=3,
        stem="做宏观面板（如 30 个省 × 25 年）回归前，为什么要考虑面板单位根检验？",
        options=(
            "A. 因为面板数据一定要做",
            "B. 因为 T 达到二三十年时序列可能非平稳，伪回归风险上升；但检验功效与截面相关会影响结论",
            "C. 只有 N 很大时才需要",
            "D. 面板单位根检验可以替代协整检验",
        ),
        answer="B",
        explanation="T 较长时非平稳问题不能忽略，但面板单位根检验对截面相关很敏感，"
        "结论也常互相矛盾。实践上应把「检验结果 + 经济学判断 + 稳健性」放在一起看，而不是机械照做。",
    ),
    # ---------------------------------------------------------------- 事件研究
    _c(
        id="ev-c1", concept="event", dimension="conceptual", kind="choice", difficulty=2,
        stem="事件研究里的「异常收益」指的是？",
        options=(
            "A. 股票的实际收益率",
            "B. 实际收益减去按正常收益模型算出的预期收益",
            "C. 事件窗口内收益率的方差",
            "D. 相对市场指数的超额风险",
        ),
        answer="B",
        explanation="异常收益 = 实际 − 正常。正常收益由估计窗口估出的模型给出，代表「如果没有这件事本该发生什么」。",
    ),
    _c(
        id="ev-c2", concept="event", dimension="conceptual", kind="choice", difficulty=2,
        stem="估计窗口与事件窗口的关系是？",
        options=(
            "A. 两者可以重叠，重叠越多估计越准",
            "B. 估计窗口用来估正常收益模型的参数，必须与事件窗口分开，通常取事件前一段",
            "C. 估计窗口必须在事件之后",
            "D. 两者是同一个概念的不同叫法",
        ),
        answer="B",
        explanation="重叠会让事件本身污染参数估计，异常收益被人为压小。惯例是事件前 120–250 个交易日，并留出几天的间隔。",
    ),
    _c(
        id="ev-c3", concept="event", dimension="conceptual", kind="choice", difficulty=3,
        stem="CAR（累计异常收益）衡量的是？",
        options=(
            "A. 单日异常收益的绝对值",
            "B. 事件窗口内各日异常收益的加总，代表窗口整体的信息含量",
            "C. 异常收益的横截面标准差",
            "D. 事件前后的收益差",
        ),
        answer="B",
        explanation="CAR 是窗口内的累加。它假设异常收益不会在窗口内相互抵消——如果事件效应本身有正有负，累加会掩盖结构，此时应逐日看。",
    ),
    _c(
        id="ev-m1", concept="event", dimension="mathematical", kind="numeric", difficulty=2,
        stem="市场模型估出 α = 0.001、β = 1.2，事件日市场收益 0.02，个股实际收益 0.04。当天的异常收益是多少？",
        answer="0.015", tolerance=0.001,
        explanation="正常收益 = 0.001 + 1.2 × 0.02 = 0.025，异常收益 = 0.04 − 0.025 = 0.015。",
    ),
    _c(
        id="ev-m2", concept="event", dimension="mathematical", kind="numeric", difficulty=2,
        stem="事件窗口三天（−1, 0, +1）的异常收益分别为 0.010、−0.005、0.008。CAR 是多少？",
        answer="0.013", tolerance=0.001,
        explanation="CAR = 0.010 − 0.005 + 0.008 = 0.013。注意中间那天的负值不能忽略——只报事件日会高估效应。",
    ),
    _c(
        id="ev-m3", concept="event", dimension="mathematical", kind="choice", difficulty=3,
        stem="对 N 家公司的事件异常收益做横截面检验，统计量通常怎么构造？",
        options=(
            "A. 异常收益之和除以 N",
            "B. 平均异常收益除以「标准差 / √N」",
            "C. 每家公司 t 值的算术平均",
            "D. 异常收益的最大值除以标准差",
        ),
        answer="B",
        explanation="就是单样本 t 检验：mean(AR) / (sd(AR)/√N)。把各家 t 值再平均是错的——它忽略了个股估计精度的差异，也放大了相关性。",
    ),
    _c(
        id="ev-a1", concept="event", dimension="application", kind="choice", difficulty=2,
        stem="要研究某并购公告的市场反应，估计窗口最合理的选择是？",
        options=(
            "A. 公告当天及前后各一天",
            "B. 公告前 200 个交易日左右，与事件窗口留出间隔",
            "C. 公告后 200 个交易日",
            "D. 全样本期，越长越准",
        ),
        answer="B",
        explanation="A 是事件窗口，不是估计窗口；C 有前视偏误。估计窗口要「干净」且足够长以稳定参数，惯例 120–250 天，并在事件前留 5–10 天缓冲。",
    ),
    _c(
        id="ev-a2", concept="event", dimension="application", kind="choice", difficulty=3,
        stem="公告前 5 天股价已明显上涨，怀疑信息提前泄露。最合适的处理是？",
        options=(
            "A. 只保留事件当天，其他天删掉",
            "B. 把事件窗口向前扩展（如 −5 到 +1），分别报告含与不含泄露期的结果",
            "C. 把估计窗口也扩展到公告前 5 天",
            "D. 改用年度数据",
        ),
        answer="B",
        explanation="泄露意味着效应发生在「事件日」之前，只看 t=0 会漏掉大部分。扩展窗口 + 报告两种口径，是处理泄露的标准做法。",
    ),
    _c(
        id="ev-a3", concept="event", dimension="application", kind="choice", difficulty=3,
        stem="同一政策在同一天影响 300 家公司。做横截面 t 检验时最需要注意？",
        options=(
            "A. 样本量大，t 检验一定可靠",
            "B. 同日事件使异常收益高度相关，普通 t 检验会高估显著性，应按日聚类或用组合法（portfolio approach）",
            "C. 应该把 300 家拆成 300 个独立研究",
            "D. 改用固定效应模型",
        ),
        answer="B",
        explanation="同一天同一冲击，300 家公司其实只提供「一个」观测。组合法把所有公司合成一个组合，按时间序列做检验，是更稳妥的做法。",
        misconception="cluster_fix",
    ),
    _c(
        id="ev-j1", concept="event", dimension="judgment", kind="short", difficulty=3,
        stem="某研究写道：「并购公告的 CAR 显著为正，因此并购为股东创造了价值。」请指出至少两个问题。",
        rubric=(
            RubricPoint("显著只说明异常收益不为零，不等于「创造价值」的福利判断", ("不等于", "福利", "价值判断", "不等于创造")),
            RubricPoint("可能有混杂事件或信息泄露，效应未必来自该公告", ("混杂", "泄露", "同期", "其他消息")),
            RubricPoint("市场反应是预期修正，不等于长期经营绩效", ("预期", "长期", "绩效", "短期")),
        ),
        explanation="CAR 衡量的是「预期被修正了多少」，不是「创造了多少价值」。而且同期公告、泄露、市场整体情绪都会混进来。",
    ),
    _c(
        id="ev-j2", concept="event", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「估计窗口越长，参数估得越准，所以越长越好。」请评价。",
        rubric=(
            RubricPoint("窗口越长越可能跨越结构变化，参数稳定性反而下降", ("结构变化", "稳定", "参数", "越差")),
            RubricPoint("长期窗口会混入其他事件与行业变迁", ("其他事件", "混入", "行业")),
            RubricPoint("常规做法是 120–250 天，并做窗口敏感性检验", ("120", "250", "敏感性", "稳健")),
        ),
        explanation="参数稳定性和估计精度是两回事。窗口太长会把不同市场环境的数据混在一起，β 不再是「事件前那个 β」。",
    ),
    _c(
        id="ev-j3", concept="event", dimension="judgment", kind="choice", difficulty=2,
        stem="一次事件研究得到「平均 CAR = 2%，显著为正」。这个结论的适用范围是？",
        options=(
            "A. 可以推广到所有同类事件",
            "B. 只对该样本、该事件类型、该窗口成立；换个窗口或样本可能不同",
            "C. 可以推广到所有股票市场",
            "D. 说明该事件对所有公司都有利",
        ),
        answer="B",
        explanation="事件研究的结论高度依赖样本选择与窗口设定。审稿人几乎一定会要求：换窗口、换基准模型、分样本，看结论是否稳定。",
    ),
    # ---------------------------------------------------------------- Fama-MacBeth
    _c(
        id="fm-c1", concept="fm", dimension="conceptual", kind="choice", difficulty=2,
        stem="Fama-MacBeth 两步回归的两个步骤分别在做什么？",
        options=(
            "A. 第一步估因子收益，第二步估因子暴露",
            "B. 第一步用时间序列估每个资产的因子暴露，第二步逐期做横截面回归估因子收益",
            "C. 两步都是横截面回归，只是样本期不同",
            "D. 第一步做固定效应，第二步做随机效应",
        ),
        answer="B",
        explanation="顺序不能颠倒：先有「每个资产承担多少风险」，才能给风险定价。",
    ),
    _c(
        id="fm-c2", concept="fm", dimension="conceptual", kind="choice", difficulty=3,
        stem="为什么第二步要在每个时点各做一次横截面回归，而不是把面板堆在一起跑一次？",
        options=(
            "A. 因为横截面回归更简单",
            "B. 因为因子收益是逐期变化的，堆在一起会被时期效应掩盖；逐期估再平均，才能得到「平均风险价格」及其时序标准误",
            "C. 因为面板数据不能做回归",
            "D. 为了让 R² 更高",
        ),
        answer="B",
        explanation="逐期回归的本质是「把时间维度当作重复实验」。这样标准误来自 T 个系数的波动，而不是把 T×N 个观测假装成独立样本。",
    ),
    _c(
        id="fm-c3", concept="fm", dimension="conceptual", kind="choice", difficulty=3,
        stem="Fama-MacBeth 估计量的标准误是根据什么算的？",
        options=(
            "A. 全部 T×N 个观测的残差",
            "B. T 期横截面系数的时序标准差除以 √T",
            "C. 单期横截面回归的标准误",
            "D. 因子暴露的标准差",
        ),
        answer="B",
        explanation="SE = sd(γ̂_t)/√T。这也是 FM 最常被误用的地方：用 N 去算标准误会让 t 值虚高一个数量级。",
        misconception="cluster_fix",
    ),
    _c(
        id="fm-m1", concept="fm", dimension="mathematical", kind="numeric", difficulty=3,
        stem="60 期横截面回归得到因子收益的均值 0.5%、时序标准差 2%。Fama-MacBeth t 值是多少？（保留两位小数）",
        answer="1.94", tolerance=0.05,
        explanation="SE = 0.02/√60 ≈ 0.00258，t = 0.005/0.00258 ≈ 1.94。样本有 60×N 个观测，但独立信息只有 60 期。",
    ),
    _c(
        id="fm-m2", concept="fm", dimension="mathematical", kind="choice", difficulty=2,
        stem="T = 60 期的 Fama-MacBeth 估计，检验因子收益是否为零时，t 分布的自由度是？",
        options=(
            "A. 60 × N − 1",
            "B. 59",
            "C. N − 1",
            "D. 无法确定",
        ),
        answer="B",
        explanation="用的是 T 个系数的均值和标准差，所以自由度是 T − 1。样本里的 N 不增加这里的独立信息量。",
    ),
    _c(
        id="fm-m3", concept="fm", dimension="mathematical", kind="choice", difficulty=3,
        stem="Shanken 修正主要针对 Fama-MacBeth 标准误的哪个问题？",
        options=(
            "A. 残差异方差",
            "B. 第二步回归的解释变量 β̂ 是第一步估出来的，带有估计误差（errors-in-variables）",
            "C. 样本期太短",
            "D. 因子个数太多",
        ),
        answer="B",
        explanation="β̂ 不是真值，把它当已知量代入第二步会低估标准误。Shanken 修正把这份额外不确定性加回去，通常会让标准误变大。",
    ),
    _c(
        id="fm-a1", concept="fm", dimension="application", kind="choice", difficulty=2,
        stem="要跑一次 Fama-MacBeth，对数据的基本要求是？",
        options=(
            "A. 只要截面公司足够多即可，时间长度无所谓",
            "B. 横截面要有足够多的资产，时间序列也要有足够长的期数（月度通常 20 年以上）",
            "C. 必须是平衡面板且没有缺失",
            "D. 必须有外生政策冲击",
        ),
        answer="B",
        explanation="两个维度都要够：N 太小时单期系数噪声大，T 太小时平均值的标准误大。月度数据常见 30–50 年，季度数据期数更少、功效更低。",
    ),
    _c(
        id="fm-a2", concept="fm", dimension="application", kind="choice", difficulty=3,
        stem="第二步的逐期横截面系数时正时负、波动很大，平均值不显著。最合理的解读是？",
        options=(
            "A. 数据有错",
            "B. 可能确实没有稳定的风险溢价，也可能是期数太少导致功效不足，应报告逐期分布而不是只看均值",
            "C. 说明第一步估错了",
            "D. 应该改用 OLS 直接跑",
        ),
        answer="B",
        explanation="「平均不显著」有两种解释，逐期系数的分布能区分：若系数围绕零对称波动，说明没有稳定溢价；若集中在正区间但噪声大，可能只是功效不足。",
    ),
    _c(
        id="fm-a3", concept="fm", dimension="application", kind="choice", difficulty=3,
        stem="把面板堆起来跑一次 Pooled OLS，与 Fama-MacBeth 的主要区别是？",
        options=(
            "A. 两者完全等价",
            "B. Pooled OLS 给每个「观测」等权，受样本期长度与时期效应影响；FM 给每个「时期」等权，更稳健",
            "C. FM 不需要估计因子暴露",
            "D. Pooled OLS 的标准误一定更大",
        ),
        answer="B",
        explanation="如果某些年份公司数特别多，Pooled OLS 会让那些年份主导结果；FM 每期只投一票。这也是 FM 在资产定价里成为标准做法的一个原因。",
    ),
    _c(
        id="fm-j1", concept="fm", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「Fama-MacBeth 回归有 60 期、每期 500 家公司，样本量 30000，所以 t 值很可靠。」请评价。",
        rubric=(
            RubricPoint("独立信息来自期数 T，不是 T×N", ("独立", "期数", "T", "不是")),
            RubricPoint("标准误应按 T 期系数的时序标准差计算", ("时序", "标准差", "sqrt", "√T")),
            RubricPoint("横截面相关与 β 估计误差会进一步影响推断", ("相关", "估计误差", "Shanken")),
        ),
        explanation="30000 个观测背后只有 60 次独立实验。把 N 当样本量算标准误，t 值会被放大 √N 倍。",
        misconception="cluster_fix",
    ),
    _c(
        id="fm-j2", concept="fm", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「第一步的 β 用全样本估出来最准，所以就用全样本。」请评价。",
        rubric=(
            RubricPoint("全样本估 β 会把未来信息带进当期，构成前视偏误", ("前视", "未来", "信息", "偏误")),
            RubricPoint("做法上应使用滚动或扩展窗口，只用当期之前的数据", ("滚动", "扩展窗口", "历史")),
            RubricPoint("还应检查 β 在样本期内是否稳定", ("稳定", "结构变化", "分段")),
        ),
        explanation="资产定价研究里这是硬性要求：t 期的横截面只能用 t 期之前的信息估暴露，否则等于用答案做题。",
    ),
    _c(
        id="fm-j3", concept="fm", dimension="judgment", kind="choice", difficulty=2,
        stem="Fama-MacBeth 回归得到「某因子溢价显著为正」，能说明什么？",
        options=(
            "A. 说明该因子与收益有因果关系",
            "B. 说明在该样本期与该模型设定下，承担该因子暴露平均能获得补偿；不能直接推出因果或可交易策略",
            "C. 说明市场是有效的",
            "D. 说明模型一定正确",
        ),
        answer="B",
        explanation="它检验的是「定价误差是否与暴露相关」。显著可能来自遗漏因子、样本期特殊、或数据挖掘——离「因果」和「可赚钱」都还有距离。",
        misconception="correlation_causal",
    ),
    # ---------------------------------------------------------------- 受限因变量
    _c(
        id="ld-c1", concept="ldv", dimension="conceptual", kind="choice", difficulty=1,
        stem="因变量只有 0 和 1 两种取值时，为什么不该直接跑 OLS？",
        options=(
            "A. 因为样本量会不够",
            "B. 因为线性模型的预测值会超出 [0,1]，且把概率的边际效应当成常数",
            "C. 因为 OLS 无法计算 R²",
            "D. 因为 0/1 变量没有方差",
        ),
        answer="B",
        explanation="概率必须落在 [0,1]，而且越接近边界越难再变。线性设定违背这两点，还可能产生异方差——残差方差随 p(1−p) 变化。",
    ),
    _c(
        id="ld-c2", concept="ldv", dimension="conceptual", kind="choice", difficulty=2,
        stem="Logit 模型里系数 β = 0.7 的正确含义是？",
        options=(
            "A. x 增加 1 单位，概率增加 0.7",
            "B. x 增加 1 单位，对数几率（log odds）增加 0.7，即几率变为 e^0.7 ≈ 2 倍",
            "C. x 增加 1 单位，概率增加 70%",
            "D. x 对概率没有影响",
        ),
        answer="B",
        explanation="logit 是「对数几率」模型：log(p/(1−p)) = x'β。系数是 log odds 的变化，换算成概率还要看当前 p 在哪。",
        misconception="pvalue_effect",
    ),
    _c(
        id="ld-c3", concept="ldv", dimension="conceptual", kind="choice", difficulty=3,
        stem="Tobit 模型与「两部分模型（hurdle）」的关键区别是？",
        options=(
            "A. 两者完全等价",
            "B. Tobit 假设「是否为正」和「正多少」由同一个过程决定；两部分模型允许两个过程不同",
            "C. Tobit 只能用于计数数据",
            "D. 两部分模型不需要任何假设",
        ),
        answer="B",
        explanation="比如「是否捐款」和「捐多少」很可能是两个决策。Tobit 强行把它们绑在一起，会同时估偏两个边际效应——这是 Tobit 最常见的误用。",
    ),
    _c(
        id="ld-m1", concept="ldv", dimension="mathematical", kind="numeric", difficulty=2,
        stem="Logit 模型中某变量系数为 0.7。对应的几率比（odds ratio）是多少？（保留两位小数）",
        answer="2.01", tolerance=0.02,
        explanation="odds ratio = e^0.7 ≈ 2.01。意思是其他条件不变时，x 增加 1 单位使「事件发生的几率」变成原来的约 2 倍。",
    ),
    _c(
        id="ld-m2", concept="ldv", dimension="mathematical", kind="numeric", difficulty=3,
        stem="Logit 模型系数 β = 0.8，在 P = 0.5 处的边际效应是多少？（用 β·P·(1−P)，保留两位小数）",
        answer="0.2", tolerance=0.01,
        explanation="0.8 × 0.5 × 0.5 = 0.2。注意边际效应在 P 接近 0 或 1 时会趋近于 0——这就是为什么不能只报一个「平均」数字而不说清在哪算的。",
    ),
    _c(
        id="ld-m3", concept="ldv", dimension="mathematical", kind="choice", difficulty=2,
        stem="同一个模型分别用 Logit 和 Probit 估计，系数大小通常？",
        options=(
            "A. 完全相同",
            "B. Logit 系数约为 Probit 的 1.6 倍，因为两者的误差项方差尺度不同",
            "C. Probit 系数总是更大",
            "D. 无法比较，只能看符号",
        ),
        answer="B",
        explanation="逻辑分布方差 π²/3 ≈ 3.29，标准正态是 1，尺度差导致系数差约 1.6 倍。所以两者只能比符号与显著性，不能直接比系数大小。",
    ),
    _c(
        id="ld-a1", concept="ldv", dimension="application", kind="choice", difficulty=2,
        stem="Logit 回归结果要报告给读者，最该报的是？",
        options=(
            "A. 只报系数和星号",
            "B. 平均边际效应（AME）及其标准误，并说明在什么取值处计算",
            "C. 只报伪 R²",
            "D. 只报几率比",
        ),
        answer="B",
        explanation="读者关心的是「x 变化对概率有多大影响」。系数是 log odds，几率比在基准概率不同的时候含义也不直观；AME 最接近直觉，且要说明计算方式。",
    ),
    _c(
        id="ld-a2", concept="ldv", dimension="application", kind="choice", difficulty=3,
        stem="某个变量能完美区分 0 和 1（完全分离），logit 系数会怎样？",
        options=(
            "A. 系数接近 0",
            "B. 系数趋向无穷、标准误爆炸，MLE 不收敛；需用 Firth 惩罚似然或剔除该变量",
            "C. 系数无偏但标准误变小",
            "D. 模型自动改成 OLS",
        ),
        answer="B",
        explanation="似然函数被推到边界，最优解在无穷远处。软件常提示「完美预测」或迭代不收敛——这时不能硬读系数。",
    ),
    _c(
        id="ld-a3", concept="ldv", dimension="application", kind="choice", difficulty=3,
        stem="面板数据、因变量是 0/1，想控制个体固定效应。最需要注意？",
        options=(
            "A. 直接用固定效应 OLS 就行",
            "B. 固定效应 logit 有附带参数问题（每个个体一个截距），T 小时有偏；通常用条件 logit 或 pooled logit + 聚类",
            "C. 固定效应 logit 与普通 logit 完全一样",
            "D. 必须改用 Tobit",
        ),
        answer="B",
        explanation="每个个体只观测几期时，个体截距估不准还会污染斜率。条件 logit 通过「只比较同一单位内部的变化」消掉截距，是标准解法。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="ld-j1", concept="ldv", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「Logit 系数 0.5，说明 x 增加一单位，事件发生的概率上升 0.5。」请评价。",
        rubric=(
            RubricPoint("系数是 log odds 的变化，不是概率的变化", ("log odds", "对数几率", "不是概率")),
            RubricPoint("概率的边际效应取决于当前概率水平，等于 β·P·(1−P)", ("边际效应", "P(1−P)", "取决于")),
            RubricPoint("应报告平均边际效应或指定点的边际效应", ("平均边际效应", "AME", "指定点")),
        ),
        explanation="把 logit 系数当概率变化，是应用论文里最常见的误读之一。0.5 的系数在 P=0.5 处对应约 0.125 的概率变化，在 P=0.9 处只有 0.045。",
        misconception="pvalue_effect",
    ),
    _c(
        id="ld-j2", concept="ldv", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「伪 R² 只有 0.1，说明这个 logit 模型没有解释力。」请评价。",
        rubric=(
            RubricPoint("伪 R² 与 OLS 的 R² 定义不同，不能按同一标准判断", ("不同", "不可比", "定义")),
            RubricPoint("离散选择模型里 0.1–0.2 已经不算低", ("0.1", "0.2", "不算低", "常见")),
            RubricPoint("应看边际效应、预测准确率、ROC/AUC 等更贴近问题的指标", ("边际效应", "预测", "AUC", "ROC")),
        ),
        explanation="伪 R² 衡量的是对数似然的相对改进，天然偏小。判断模型好坏要看它能不能把概率排序做好、边际效应是否合理。",
        misconception="r2_goodness",
    ),
    _c(
        id="ld-j3", concept="ldv", dimension="judgment", kind="choice", difficulty=2,
        stem="研究「公司是否违约」，样本里违约公司只占 1%。直接用 logit 会有什么问题？",
        options=(
            "A. 没有问题",
            "B. 罕见事件使 MLE 有偏、标准误低估；应做罕见事件校正或采用病例对照抽样并校正截距",
            "C. 应该改用 OLS",
            "D. 应该把违约公司删掉",
        ),
        answer="B",
        explanation="1% 的事件率下，普通 logit 会系统性低估概率。King & Zeng 的校正或「按结果分层抽样 + 截距校正」是常见处理。",
    ),
    # ---------------------------------------------------------------- 匹配与 PSM
    _c(
        id="ps-c1", concept="psm", dimension="conceptual", kind="choice", difficulty=2,
        stem="倾向得分匹配（PSM）主要用来处理哪类问题？",
        options=(
            "A. 可观测特征造成的选择偏误，让处理组与对照组在这些特征上可比",
            "B. 不可观测因素导致的内生性",
            "C. 异方差",
            "D. 单位根",
        ),
        answer="A",
        explanation="匹配的边界就在「可观测」这三个字。能力、偏好、私人信息这类不可观测混杂，匹配完全无能为力。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="ps-c2", concept="psm", dimension="conceptual", kind="choice", difficulty=2,
        stem="倾向得分指的是？",
        options=(
            "A. 结果变量的预测值",
            "B. 给定可观测特征时，个体接受处理的概率 P(D=1|X)",
            "C. 处理效应的估计值",
            "D. 匹配成功的比例",
        ),
        answer="B",
        explanation="它的作用是把「十个特征上都要相似」压成「一个概率上相似」，从而绕开高维匹配的维度灾难。",
    ),
    _c(
        id="ps-c3", concept="psm", dimension="conceptual", kind="choice", difficulty=3,
        stem="条件独立假设（CIA）的确切含义是？",
        options=(
            "A. 处理组与对照组的样本量相同",
            "B. 给定可观测特征 X 后，处理分配与潜在结果无关",
            "C. 处理效应在所有个体上相同",
            "D. 结果变量服从正态分布",
        ),
        answer="B",
        explanation="CIA 说「X 里已经包含了所有影响处理分配的因素」。它无法被检验——因为潜在结果观测不到，只能靠制度与理论论证。",
    ),
    _c(
        id="ps-m1", concept="psm", dimension="mathematical", kind="numeric", difficulty=2,
        stem="某协变量处理组均值 0.55、对照组均值 0.45，两组标准差都是 0.25。标准化差异是多少？（保留两位小数）",
        answer="0.4", tolerance=0.01,
        explanation="d = (0.55 − 0.45)/0.25 = 0.4。远大于 0.1 的经验门槛，说明匹配后这个变量仍然不平衡。",
    ),
    _c(
        id="ps-m2", concept="psm", dimension="mathematical", kind="choice", difficulty=2,
        stem="判断匹配后协变量是否平衡，常用的经验门槛是？",
        options=(
            "A. 标准化差异绝对值小于 0.1",
            "B. 两组均值必须完全相等",
            "C. t 检验必须显著",
            "D. 相关系数小于 0.5",
        ),
        answer="A",
        explanation="通常看标准化差异（而非 p 值）：小于 0.1 算平衡，0.25 以上通常认为严重不平衡。用 p 值会被样本量左右。",
    ),
    _c(
        id="ps-m3", concept="psm", dimension="mathematical", kind="choice", difficulty=3,
        stem="ATT 与 ATE 的区别是？",
        options=(
            "A. 完全相同",
            "B. ATT 是「对处理组而言」的平均处理效应；ATE 是「对全样本」的平均效应",
            "C. ATE 只在实验里能估",
            "D. ATT 总是大于 ATE",
        ),
        answer="B",
        explanation="匹配天然估的是 ATT：我们只能给处理组找对照。要估 ATE 还得额外加权，而且依赖「对照组的效应也能外推」这个更强假设。",
    ),
    _c(
        id="ps-a1", concept="psm", dimension="application", kind="choice", difficulty=2,
        stem="做匹配之前，第一步应该做什么？",
        options=(
            "A. 直接跑最近邻匹配看结果",
            "B. 估计倾向得分，检查两组的得分分布与共同支撑区间",
            "C. 先做稳健性检验",
            "D. 先删掉缺失值最多的变量",
        ),
        answer="B",
        explanation="没有共同支撑就谈不上匹配。先看分布，才知道有多少处理组个体能找到合格对照、结论适用于哪一段样本。",
    ),
    _c(
        id="ps-a2", concept="psm", dimension="application", kind="choice", difficulty=3,
        stem="两组的倾向得分几乎不重叠（处理组得分普遍在 0.9 以上）。应当怎么办？",
        options=(
            "A. 强行匹配，反正算法会给每个处理组找最近的对照",
            "B. 修剪（trimming）掉支撑外的样本，明确说明结论只对共同支撑区域成立",
            "C. 增加更多控制变量让得分接近",
            "D. 改用 OLS 就一定没问题",
        ),
        answer="B",
        explanation="没有可比对照时，强行匹配出来的「对照」在特征上差得很远，等于把外推当成了识别。修剪是诚实做法，但要交代丢了多少样本。",
    ),
    _c(
        id="ps-a3", concept="psm", dimension="application", kind="choice", difficulty=3,
        stem="匹配完成后，还必须做哪两件事才能让结论站得住？",
        options=(
            "A. 报告 R² 和 F 检验",
            "B. 平衡性检验（各协变量的标准化差异）+ 对不可观测混杂的敏感性分析",
            "C. 再做一次 OLS 对比系数",
            "D. 把匹配样本与非匹配样本合并",
        ),
        answer="B",
        explanation="平衡性检验证明「匹配有效」，敏感性分析（如 Rosenbaum bounds）说明「结论能承受多强的不可观测混杂」。缺任何一个，审稿都会追问。",
    ),
    _c(
        id="ps-j1", concept="psm", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「做了 PSM 就解决了内生性，可以下因果结论。」请评价。",
        rubric=(
            RubricPoint("PSM 只平衡可观测变量，挡不住不可观测混杂", ("可观测", "不可观测", "混杂")),
            RubricPoint("CIA 无法直接检验，只能靠制度与理论论证", ("CIA", "无法检验", "论证", "假设")),
            RubricPoint("匹配后还需平衡性检验与敏感性分析，结论只对共同支撑区域成立", ("平衡", "敏感性", "共同支撑")),
        ),
        explanation="PSM 是「让可观测特征可比」的工具，不是因果机器。把它当成 IV 或 DID 的替代品，是应用研究里最常见的过度声明。",
        misconception="correlation_causal",
    ),
    _c(
        id="ps-j2", concept="psm", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「匹配时卡尺放得越宽，保留的样本越多，结果越可靠。」请评价。",
        rubric=(
            RubricPoint("卡尺越宽，匹配到的对照越不相似，偏差越大", ("越宽", "不相似", "偏差")),
            RubricPoint("卡尺越窄，偏差小但样本损失大、方差大", ("越窄", "样本", "方差")),
            RubricPoint("这是偏差与方差的权衡，应报告不同卡尺下的敏感性", ("权衡", "敏感性", "稳健")),
        ),
        explanation="匹配没有免费的午餐：放宽卡尺换来精度，代价是可比性。所以标准做法是报告多个卡尺下的结果，看结论是否稳定。",
    ),
    _c(
        id="ps-j3", concept="psm", dimension="judgment", kind="choice", difficulty=2,
        stem="「双重稳健」估计（如 IPWRA）的意思是？",
        options=(
            "A. 同时用两种软件计算",
            "B. 只要倾向得分模型或结果模型有一个设定正确，估计就一致",
            "C. 结果一定比 PSM 更显著",
            "D. 不需要任何假设",
        ),
        answer="B",
        explanation="「双重」指两道保险：模型设定错一个还有救。但它仍然依赖 CIA，不能解决不可观测混杂。",
    ),
    # ---------------------------------------------------------------- 极大似然与三大检验
    _c(
        id="ml-c1", concept="mle", dimension="conceptual", kind="choice", difficulty=2,
        stem="极大似然估计在做什么？",
        options=(
            "A. 最小化残差平方和",
            "B. 选出让「观测到当前这份数据」的概率最大的参数值",
            "C. 让 R² 最大",
            "D. 让参数的后验分布方差最小",
        ),
        answer="B",
        explanation="它把数据当作已知、参数当作未知，问「哪个参数值最不让人意外地生成这份数据」。正态误差下它与 OLS 给出相同结果，但逻辑不同。",
    ),
    _c(
        id="ml-c2", concept="mle", dimension="conceptual", kind="choice", difficulty=3,
        stem="似然比（LR）、Wald、拉格朗日乘数（LM）三种检验的关系是？",
        options=(
            "A. 完全无关的三种方法",
            "B. 都基于似然，大样本下渐近等价；小样本下结论可能不同",
            "C. 只有 LR 是有效的",
            "D. 三者结果永远完全一致",
        ),
        answer="B",
        explanation="它们从不同距离度量同一个偏离：LR 比高度，Wald 比水平距离，LM 比斜率。渐近等价，但有限样本里可能一个显著一个不显著。",
    ),
    _c(
        id="ml-c3", concept="mle", dimension="conceptual", kind="choice", difficulty=3,
        stem="使用似然比检验的前提是？",
        options=(
            "A. 两个模型必须嵌套（约束模型是无约束模型的特例）",
            "B. 两个模型必须完全无关",
            "C. 样本量必须小于 100",
            "D. 因变量必须连续",
        ),
        answer="A",
        explanation="LR 比较的是同一个似然函数在两个参数空间上的最大值。非嵌套模型（比如 y 对 x 还是对 ln x）不能这样比。",
    ),
    _c(
        id="ml-m1", concept="mle", dimension="mathematical", kind="numeric", difficulty=2,
        stem="无约束模型对数似然 −120，约束模型对数似然 −130。似然比统计量 LR = 2(ℓ_UR − ℓ_R) 是多少？",
        answer="20", tolerance=0.1,
        explanation="2 × (−120 − (−130)) = 20。这个值再与 χ²(约束个数) 的临界值比较。",
    ),
    _c(
        id="ml-m2", concept="mle", dimension="mathematical", kind="numeric", difficulty=2,
        stem="约束个数为 2 时，5% 显著性水平下卡方分布的临界值约是多少？（保留两位小数）",
        answer="5.99", tolerance=0.05,
        explanation="χ²(2) 的 95% 分位数是 5.99。上题 LR = 20 远大于它，因此拒绝约束。记住 3.84（df=1）、5.99（df=2）这两个常用值。",
    ),
    _c(
        id="ml-m3", concept="mle", dimension="mathematical", kind="choice", difficulty=3,
        stem="三种检验对「需要估哪些模型」的要求是？",
        options=(
            "A. 三者都只需要无约束模型",
            "B. LR 需要两个都估；Wald 只需无约束；LM 只需约束模型",
            "C. 三者都只需要约束模型",
            "D. Wald 需要两个都估",
        ),
        answer="B",
        explanation="这是选检验的实用依据：约束模型很好估、无约束很难估时用 LM；反过来用 Wald。",
    ),
    _c(
        id="ml-a1", concept="mle", dimension="application", kind="choice", difficulty=2,
        stem="要检验「三个系数是否同时为零」，最直接的做法是？",
        options=(
            "A. 分别看三个 t 检验，都不显著就认为联合为零",
            "B. 做联合检验（F 检验或 LR/Wald），因为单个不显著不代表联合不显著",
            "C. 比较 R² 大小",
            "D. 把三个变量合并成一个",
        ),
        answer="B",
        explanation="共线性下单个系数会各自不显著，但联合检验可能强烈拒绝。逐个看 t 值是常见的误判来源。",
    ),
    _c(
        id="ml-a2", concept="mle", dimension="application", kind="choice", difficulty=3,
        stem="logit 模型估计时软件提示「迭代不收敛 / 完美预测」，最可能的原因是？",
        options=(
            "A. 样本量太大",
            "B. 完全分离：某个变量能完美区分 0 与 1，似然在边界处取得，MLE 不存在有限解",
            "C. 因变量取了对数",
            "D. 忘记加常数项",
        ),
        answer="B",
        explanation="这时系数会趋向无穷。处理：Firth 惩罚似然、剔除该变量、或合并类别。不能把不收敛的结果当估计值报。",
    ),
    _c(
        id="ml-a3", concept="mle", dimension="application", kind="choice", difficulty=3,
        stem="大样本下三种检验结论不一致（一个显著、两个不显著），最合理的处理是？",
        options=(
            "A. 挑显著的报",
            "B. 报告全部结果并说明差异，通常提示处在临界区域，不应据此下强结论",
            "C. 增大显著性水平让它们一致",
            "D. 直接删掉不显著的检验",
        ),
        answer="B",
        explanation="渐近等价意味着差异只在边界附近出现。挑着报等于用方法选择制造显著性——这本身就是 p-hacking 的一种。",
        misconception="p_hacking",
    ),
    _c(
        id="ml-j1", concept="mle", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「极大似然估计必须假设误差服从正态分布。」请评价。",
        rubric=(
            RubricPoint("MLE 只需指定数据的分布假设，正态只是其中一种选择", ("分布", "一种", "指定")),
            RubricPoint("正态误差下 MLE 与 OLS 等价，这是特例不是定义", ("等价", "OLS", "特例")),
            RubricPoint("logit / probit / 计数模型都是 MLE，但误差分布完全不同", ("logit", "probit", "计数")),
        ),
        explanation="正态是「让 MLE 退化成 OLS」的那个特例。离散选择、计数、生存模型用的都是 MLE，但分布假设各不相同。",
    ),
    _c(
        id="ml-j2", concept="mle", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「三个检验里哪个 p 值最小就用哪个，反正它们测的是同一件事。」请评价。",
        rubric=(
            RubricPoint("三者渐近等价但有限样本不同，挑最小的是选择性报告", ("渐近", "有限样本", "选择性")),
            RubricPoint("应事先确定检验方法，或全部报告", ("事先", "全部", "预先")),
            RubricPoint("差异大时提示样本量不足或模型接近边界，应谨慎解释", ("样本量", "边界", "谨慎")),
        ),
        explanation="「哪个显著用哪个」和「换控制变量直到显著」是同一类问题：用方法选择代替了假设检验。",
        misconception="p_hacking",
    ),
    _c(
        id="ml-j3", concept="mle", dimension="judgment", kind="choice", difficulty=2,
        stem="关于极大似然与 OLS 的关系，正确的说法是？",
        options=(
            "A. 两者永远给出相同结果",
            "B. 误差正态且同方差时，MLE 与 OLS 的系数估计完全相同",
            "C. OLS 是 MLE 的特例，所以 OLS 更一般",
            "D. MLE 不能用于线性回归",
        ),
        answer="B",
        explanation="正态似然对 β 求导，正好得到 OLS 的正规方程。但 MLE 还会给出 σ² 的估计，并且在非正态、非线性模型里继续可用。",
    ),
    # ---------------------------------------------------------------- 主成分
    _c(
        id="pc-c1", concept="pca", dimension="conceptual", kind="choice", difficulty=1,
        stem="主成分分析在做什么？",
        options=(
            "A. 从变量里挑出最重要的几个，其余删掉",
            "B. 找一组正交方向，使数据在这些方向上的方差依次最大",
            "C. 把变量按与因变量的相关性排序",
            "D. 对变量做聚类",
        ),
        answer="B",
        explanation="注意它不「挑变量」，而是造新变量：每个主成分都是所有原始变量的线性组合。",
    ),
    _c(
        id="pc-c2", concept="pca", dimension="conceptual", kind="choice", difficulty=2,
        stem="不同主成分之间的关系是？",
        options=(
            "A. 高度相关",
            "B. 互不相关（正交），这是构造方式保证的",
            "C. 方差都相等",
            "D. 第一个主成分方差最小",
        ),
        answer="B",
        explanation="正交变换保证主成分两两不相关，且方差依次递减。这正是它能用来对付共线性的原因。",
    ),
    _c(
        id="pc-c3", concept="pca", dimension="conceptual", kind="choice", difficulty=2,
        stem="「第一主成分解释了 40% 的方差」是什么意思？",
        options=(
            "A. 它有 40% 的观测值",
            "B. 它的方差占总方差（各变量方差之和）的 40%",
            "C. 它与因变量的相关系数是 0.4",
            "D. 它能解释 40% 的样本",
        ),
        answer="B",
        explanation="解释比例 = λ_k / Σλ，只描述「变异被概括了多少」，与因变量无关。这一点最容易被误解。",
        misconception="r2_goodness",
    ),
    _c(
        id="pc-m1", concept="pca", dimension="mathematical", kind="numeric", difficulty=2,
        stem="四个标准化变量的相关矩阵特征值为 4、2、1、1。第一主成分的解释比例是多少？（填小数）",
        answer="0.5", tolerance=0.01,
        explanation="4 / (4+2+1+1) = 0.5。标准化后总方差等于变量个数 4，所以第一主成分占了一半。",
    ),
    _c(
        id="pc-m2", concept="pca", dimension="mathematical", kind="numeric", difficulty=2,
        stem="同样的特征值 4、2、1、1，前两个主成分的累计解释比例是多少？（填小数）",
        answer="0.75", tolerance=0.01,
        explanation="(4+2)/8 = 0.75。降到两维还能保留四分之三的变异，这是选主成分个数的常用依据。",
    ),
    _c(
        id="pc-m3", concept="pca", dimension="mathematical", kind="choice", difficulty=2,
        stem="对 p 个变量做标准化后再做 PCA，总方差等于？",
        options=(
            "A. 1",
            "B. p（每个标准化变量方差为 1）",
            "C. 取决于样本量",
            "D. 无法确定",
        ),
        answer="B",
        explanation="标准化后每个变量方差为 1，总方差就是 p。所以解释比例的分母很直观：p 个主成分平均每个 1/p。",
    ),
    _c(
        id="pc-a1", concept="pca", dimension="application", kind="choice", difficulty=2,
        stem="变量里既有资产规模（亿元）又有 ROA（百分比），做 PCA 前必须做什么？",
        options=(
            "A. 什么都不用做",
            "B. 标准化，否则量纲大的变量会主导所有主成分",
            "C. 先取对数即可",
            "D. 先删掉 ROA",
        ),
        answer="B",
        explanation="PCA 按方差找方向，方差受量纲影响。不标准化时，第一主成分往往就是「规模」本身——这不是降维，是被量纲绑架。",
    ),
    _c(
        id="pc-a2", concept="pca", dimension="application", kind="choice", difficulty=2,
        stem="该保留几个主成分，通常依据什么判断？",
        options=(
            "A. 保留全部，反正不损失信息",
            "B. 累计解释比例（如 80%）与碎石图拐点，并结合可解释性",
            "C. 保留特征值大于 0 的全部",
            "D. 固定保留 3 个",
        ),
        answer="B",
        explanation="纯统计准则（Kaiser 准则 λ>1、碎石图）只给参考。如果某个主成分无法解释其经济含义，保留它反而会让结论难以辩护。",
    ),
    _c(
        id="pc-a3", concept="pca", dimension="application", kind="choice", difficulty=3,
        stem="用 PCA 把 10 个共线变量降到 2 个主成分，再拿主成分对 y 回归。最需要注意？",
        options=(
            "A. 主成分一定显著",
            "B. 主成分通常没有直接经济含义，且第一阶段的降维误差未计入标准误",
            "C. 回归结果一定比原模型好",
            "D. 不需要报告原始变量",
        ),
        answer="B",
        explanation="这类「生成回归量」的做法，第二阶段标准误需要修正（bootstrap 或把第一阶段纳入）。否则会低估不确定性。",
        misconception="multicollinearity_drop",
    ),
    _c(
        id="pc-j1", concept="pca", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「第一主成分载荷最大的是规模和杠杆，所以它就是『财务风险因子』。」请评价。",
        rubric=(
            RubricPoint("主成分是线性组合，命名是解释性工作，不是统计结论", ("线性组合", "命名", "解释", "不是统计")),
            RubricPoint("需要检查载荷符号与稳定性（换样本是否一致）", ("载荷", "符号", "稳定", "换样本")),
            RubricPoint("命名后仍要说明它与已有因子的区别，避免同义反复", ("区别", "已有", "因子", "重复")),
        ),
        explanation="给主成分起名字很容易滑向「讲故事」。要证明它有意义，得看载荷是否稳定、是否与已知因子重复、是否有独立预测力。",
    ),
    _c(
        id="pc-j2", concept="pca", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「主成分保留得越多，信息损失越小，所以越多越好。」请评价。",
        rubric=(
            RubricPoint("保留全部主成分等于没降维，共线性与维度问题都还在", ("等于没降维", "共线", "维度")),
            RubricPoint("降维的目的是换取可解释性与稳定性，需要权衡", ("权衡", "可解释", "稳定")),
            RubricPoint("应按累计解释比例、碎石图与经济学含义共同决定", ("累计", "碎石", "含义")),
        ),
        explanation="保留全部主成分只是换了一组坐标，问题原封不动。降维本身有代价，关键是代价换来什么。",
    ),
    _c(
        id="pc-j3", concept="pca", dimension="judgment", kind="choice", difficulty=2,
        stem="用主成分替代原变量做回归，R² 会怎样？",
        options=(
            "A. 一定提高",
            "B. 若保留了全部主成分，R² 与原模型相同；若只保留部分，R² 通常下降",
            "C. 一定下降",
            "D. 与主成分个数无关",
        ),
        answer="B",
        explanation="主成分是原变量的线性变换，全保留时张成同一空间，拟合完全相同。降维必然丢掉一些解释力——这是它用来换稳定性的代价。",
        misconception="r2_goodness",
    ),
    # ---------------------------------------------------------------- AR / MA / ARMA
    _c(
        id="ar-c1", concept="ar", dimension="conceptual", kind="choice", difficulty=1,
        stem="AR 模型与 MA 模型的核心区别是？",
        options=(
            "A. AR 用滞后扰动，MA 用滞后值",
            "B. AR 用滞后值（过去的 y），MA 用滞后扰动（过去的意外）",
            "C. AR 只能用于平稳序列，MA 不能",
            "D. 两者完全等价",
        ),
        answer="B",
        explanation="AR 是「今天的值依赖昨天的值」，MA 是「今天的值依赖昨天没被解释掉的那部分」。ARMA 把两者合在一起。",
    ),
    _c(
        id="ar-c2", concept="ar", dimension="conceptual", kind="choice", difficulty=2,
        stem="AR(1) 模型 y_t = c + φ·y_{t−1} + e_t 平稳的条件是？",
        options=(
            "A. φ > 1",
            "B. |φ| < 1",
            "C. φ = 1",
            "D. 对 φ 没有要求",
        ),
        answer="B",
        explanation="|φ| < 1 时冲击会衰减，序列围绕 c/(1−φ) 波动；φ = 1 是随机游走（单位根），|φ| > 1 会爆炸。",
        misconception="level_regression",
    ),
    _c(
        id="ar-c3", concept="ar", dimension="conceptual", kind="choice", difficulty=3,
        stem="用 ACF / PACF 判断阶数，通常的规则是？",
        options=(
            "A. AR(p)：ACF 在 p 阶后截断；MA(q)：PACF 在 q 阶后截断",
            "B. AR(p)：PACF 在 p 阶后截断、ACF 拖尾；MA(q)：ACF 在 q 阶后截断、PACF 拖尾",
            "C. 两者都看 ACF 是否截断",
            "D. ACF/PACF 无法判断阶数",
        ),
        answer="B",
        explanation="这个口诀最容易记反。理由：AR 的 ACF 是 φ^k 形式（拖尾），而 PACF 在 p 阶后为 0；MA 正好相反。",
    ),
    _c(
        id="ar-m1", concept="ar", dimension="mathematical", kind="numeric", difficulty=2,
        stem="AR(1) 模型的自回归系数 φ = 0.6，无常数项。滞后 2 期的自相关系数 ρ₂ 是多少？",
        answer="0.36", tolerance=0.01,
        explanation="AR(1) 的 ρ_k = φ^k，所以 ρ₂ = 0.6² = 0.36。这也解释了为什么 AR(1) 的 ACF 呈指数衰减（拖尾）。",
    ),
    _c(
        id="ar-m2", concept="ar", dimension="mathematical", kind="numeric", difficulty=2,
        stem="AR(1)：y_t = 2 + 0.5·y_{t−1} + e_t。这个序列的无条件均值是多少？",
        answer="4", tolerance=0.05,
        explanation="均值 = c/(1−φ) = 2/(1−0.5) = 4。常数项不是均值，要除以 (1−φ)。",
    ),
    _c(
        id="ar-m3", concept="ar", dimension="mathematical", kind="numeric", difficulty=3,
        stem="AR(1) 系数 φ = 0.5，扰动方差 σ² = 1。序列的无条件方差是多少？（保留两位小数）",
        answer="1.33", tolerance=0.02,
        explanation="Var = σ²/(1−φ²) = 1/(1−0.25) ≈ 1.33。φ 越接近 1，方差越大——冲击累积得更久。",
    ),
    _c(
        id="ar-a1", concept="ar", dimension="application", kind="choice", difficulty=2,
        stem="拿到一条日度收益率序列，要建 ARMA 模型，合理的流程是？",
        options=(
            "A. 直接试所有阶数，挑 AIC 最小的",
            "B. 先检验平稳性并必要时差分 → 看 ACF/PACF 定初阶 → 估计 → 检验残差是否为白噪声",
            "C. 先做回归，再加滞后项",
            "D. 只看 R² 选模型",
        ),
        answer="B",
        explanation="定阶只是起点。真正的验收标准是残差不再有可利用的自相关——否则说明模型没把动态结构吃干净。",
    ),
    _c(
        id="ar-a2", concept="ar", dimension="application", kind="choice", difficulty=2,
        stem="ARMA(1,1) 估计完，残差的 Ljung-Box 检验 p = 0.003。应当？",
        options=(
            "A. 模型没问题，p 值小说明拟合好",
            "B. 残差仍有自相关，说明阶数不够或结构没抓对，应提高阶数或换模型",
            "C. 把显著性水平改成 1%",
            "D. 直接用来预测",
        ),
        answer="B",
        explanation="Ljung-Box 的原假设是「残差无自相关」。p 很小意味着还有结构没被解释，此时预测会系统性地漏掉信息。",
    ),
    _c(
        id="ar-a3", concept="ar", dimension="application", kind="choice", difficulty=3,
        stem="对已经平稳的序列又做了一次差分，最可能的后果是？",
        options=(
            "A. 提高预测精度",
            "B. 引入不可逆的 MA 单位根（过度差分），放大方差、损害预测",
            "C. 让序列变成白噪声",
            "D. 没有任何影响",
        ),
        answer="B",
        explanation="过度差分把本可保留的信息扔掉了，还会造成人为的负自相关。差分前必须先做单位根检验。",
    ),
    _c(
        id="ar-j1", concept="ar", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「ACF 在 2 阶后截断，所以这是 AR(2)。」请指出问题。",
        rubric=(
            RubricPoint("ACF 截断对应的是 MA，不是 AR", ("ACF", "MA", "截断")),
            RubricPoint("AR 的特征是 PACF 截断、ACF 拖尾", ("PACF", "拖尾", "AR")),
            RubricPoint("定阶还需结合信息准则与残差白噪声检验", ("AIC", "信息准则", "残差")),
        ),
        explanation="这个口诀记反会导致模型方向错。更稳的做法是同时看 ACF/PACF，并用 AIC/BIC 与残差检验确认。",
    ),
    _c(
        id="ar-j2", concept="ar", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「ARMA 模型样本内拟合得很好，所以预测一定准。」请评价。",
        rubric=(
            RubricPoint("样本内拟合与样本外预测是两件事", ("样本内", "样本外", "两件事")),
            RubricPoint("要留出验证期或用滚动预测评估 RMSE/MAE", ("验证", "滚动", "RMSE", "MAE")),
            RubricPoint("结构变化会让历史参数失效", ("结构变化", "参数", "失效")),
        ),
        explanation="时序模型最容易在样本内漂亮、样本外崩掉。参数不稳定、结构突变都会让历史规律失效。",
    ),
    _c(
        id="ar-j3", concept="ar", dimension="judgment", kind="choice", difficulty=2,
        stem="评价 ARMA 模型时，比 R² 更合适的指标是？",
        options=(
            "A. R² 越高越好",
            "B. 信息准则（AIC/BIC）+ 残差白噪声检验 + 样本外预测误差",
            "C. 系数显著性个数",
            "D. 样本量大小",
        ),
        answer="B",
        explanation="时序模型的 R² 常被趋势与持续性抬高，几乎必然很大。判断好坏要看「残差里还有没有可用信息」和「样本外能不能预测」。",
        misconception="r2_goodness",
    ),
    # ---------------------------------------------------------------- 向量自回归
    _c(
        id="va-c1", concept="var", dimension="conceptual", kind="choice", difficulty=2,
        stem="VAR 模型与单变量 AR 模型的核心区别是？",
        options=(
            "A. VAR 只能用季度数据",
            "B. VAR 同时建模多个序列，每个方程都包含所有变量的滞后项",
            "C. VAR 不需要平稳性",
            "D. VAR 只估计一个方程",
        ),
        answer="B",
        explanation="VAR 把「谁影响谁」交给数据决定：每个变量都对所有变量的滞后项回归，因此能刻画双向反馈。",
    ),
    _c(
        id="va-c2", concept="var", dimension="conceptual", kind="choice", difficulty=3,
        stem="「X 格兰杰因果 Y」的正确含义是？",
        options=(
            "A. X 是 Y 的原因，改变 X 就能改变 Y",
            "B. X 的过去值对预测 Y 有额外帮助，超出 Y 自身滞后项提供的信息",
            "C. Y 的过去值能预测 X",
            "D. X 与 Y 同期相关",
        ),
        answer="B",
        explanation="它只说明「预测力」，不说明机制。可能存在第三个变量同时驱动两者——所以格兰杰因果不能当因果结论。",
        misconception="correlation_causal",
    ),
    _c(
        id="va-c3", concept="var", dimension="conceptual", kind="choice", difficulty=3,
        stem="脉冲响应函数（IRF）回答的是什么问题？",
        options=(
            "A. 某个变量对另一个变量的同期相关系数",
            "B. 对某个冲击施加一次单位变动后，各变量在后续各期的反应路径",
            "C. 模型的拟合优度",
            "D. 滞后阶数该取多少",
        ),
        answer="B",
        explanation="IRF 是 VAR 的主要输出：它把「冲击 → 传播 → 消退」画成一条曲线，比系数矩阵直观得多。",
    ),
    _c(
        id="va-m1", concept="var", dimension="mathematical", kind="numeric", difficulty=3,
        stem="两个变量、滞后 4 阶的 VAR（含常数项），每个方程有多少个待估参数？",
        answer="9", tolerance=0.1,
        explanation="常数项 1 + 两个变量各 4 阶滞后 = 1 + 2×4 = 9。整个系统有两个方程，共 18 个参数。",
    ),
    _c(
        id="va-m2", concept="var", dimension="mathematical", kind="choice", difficulty=3,
        stem="k 个变量、p 阶滞后的 VAR，每个方程的待估参数个数是？",
        options=(
            "A. k + p",
            "B. 1 + k·p",
            "C. k·p",
            "D. k²·p",
        ),
        answer="B",
        explanation="1 个常数项 + k 个变量各 p 阶滞后。整个系统共 k 个方程，总参数是 k(1+kp)——变量一多就迅速吃掉自由度。",
    ),
    _c(
        id="va-m3", concept="var", dimension="mathematical", kind="choice", difficulty=2,
        stem="方差分解（variance decomposition）中各变量贡献之和等于？",
        options=(
            "A. R²",
            "B. 1（100%）",
            "C. 变量个数",
            "D. 滞后阶数",
        ),
        answer="B",
        explanation="它把某个变量预测误差的方差按来源拆开，各来源占比之和为 1。用来看「谁的冲击是主要波动源」。",
    ),
    _c(
        id="va-a1", concept="var", dimension="application", kind="choice", difficulty=2,
        stem="研究「货币政策与股价的相互影响」，为什么 VAR 比单个 AR 更合适？",
        options=(
            "A. VAR 的 R² 更高",
            "B. 两者存在双向反馈，单方程会把内生性混进残差；VAR 让所有变量互为解释变量",
            "C. VAR 不需要数据",
            "D. VAR 能自动处理单位根",
        ),
        answer="B",
        explanation="股价影响政策预期、政策又影响股价——这正是联立性问题。VAR 用「都当内生」的方式绕开了设定谁因谁果的难题。",
    ),
    _c(
        id="va-a2", concept="var", dimension="application", kind="choice", difficulty=3,
        stem="Cholesky 分解的变量排序会改变脉冲响应结果，这说明？",
        options=(
            "A. 计算有误",
            "B. 识别假设在起作用：排在前面的变量被认为当期不受后面变量影响，排序必须由经济逻辑支撑",
            "C. 应该随机排序",
            "D. 应该只保留一个变量",
        ),
        answer="B",
        explanation="排序就是「同期因果方向」的假设。稳健做法是报告多种排序，看结论是否依赖它；也可以用 SVAR 施加理论约束。",
    ),
    _c(
        id="va-a3", concept="var", dimension="application", kind="choice", difficulty=3,
        stem="两个变量都是 I(1)，且存在协整关系。应该用什么模型？",
        options=(
            "A. 直接对水平值做 VAR",
            "B. 向量误差修正模型（VECM），同时刻画长期均衡与短期调整",
            "C. 只做单变量 AR",
            "D. 先做一次差分就不管了",
        ),
        answer="B",
        explanation="水平值 VAR 在协整情形下设定有误（遗漏误差修正项）；纯差分 VAR 又丢掉长期关系。VECM 是标准解法。",
        misconception="level_regression",
    ),
    _c(
        id="va-j1", concept="var", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「格兰杰因果检验显著，说明 X 导致了 Y。」请评价。",
        rubric=(
            RubricPoint("格兰杰因果只说明预测力，不是因果机制", ("预测", "不是因果", "机制")),
            RubricPoint("遗漏的共同驱动变量会造成伪因果", ("共同", "遗漏", "第三变量")),
            RubricPoint("要主张因果需识别策略或理论机制支撑", ("识别", "理论", "机制")),
        ),
        explanation="「过去值有增量预测力」离「改变 X 会改变 Y」差得很远。这个术语本身容易误导，报告时要写清含义。",
        misconception="correlation_causal",
    ),
    _c(
        id="va-j2", concept="var", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「VAR 的系数矩阵能直接说明每个变量的影响大小。」请评价。",
        rubric=(
            RubricPoint("VAR 系数几乎无法单独解读，需要脉冲响应与方差分解", ("脉冲响应", "方差分解", "无法解读")),
            RubricPoint("系数之间相互依赖，单看一个会误判", ("相互", "依赖", "同时")),
            RubricPoint("应报告 IRF 的置信区间与稳定性", ("置信区间", "稳健", "稳定性")),
        ),
        explanation="VAR 的系数是「控制其他滞后项后的偏效应」，且不同方程之间耦合。标准做法是把系数翻译成 IRF 曲线。",
    ),
    _c(
        id="va-j3", concept="var", dimension="judgment", kind="choice", difficulty=2,
        stem="想把 20 个宏观变量都放进 VAR，主要风险是？",
        options=(
            "A. 没有风险，变量越多越好",
            "B. 参数按 k²p 增长，自由度迅速不足，估计极不稳定",
            "C. 会让样本量变少",
            "D. 会让单位根消失",
        ),
        answer="B",
        explanation="20 个变量、4 阶滞后就有 20×(1+80)=1620 个参数。实践中要么降维（因子增广 VAR）、要么用小型 VAR 加理论约束。",
    ),
    # ---------------------------------------------------------------- ARCH / GARCH
    _c(
        id="ga-c1", concept="garch", dimension="conceptual", kind="choice", difficulty=2,
        stem="GARCH 模型在建模什么？",
        options=(
            "A. 收益的均值",
            "B. 收益的条件方差（波动率）如何随过去冲击与过去方差变化",
            "C. 收益的方向",
            "D. 变量的长期趋势",
        ),
        answer="B",
        explanation="GARCH 是「方差的方程」：均值方程照常估，第二个方程描述波动率。所以它能预测「明天会有多剧烈」，不能预测涨跌。",
    ),
    _c(
        id="ga-c2", concept="garch", dimension="conceptual", kind="choice", difficulty=1,
        stem="「波动率聚集」指的是？",
        options=(
            "A. 收益率均值在不同时期不同",
            "B. 大波动之后往往跟着大波动，小波动之后跟着小波动",
            "C. 波动率随时间线性上升",
            "D. 收益率服从正态分布",
        ),
        answer="B",
        explanation="这是金融时间序列最稳的经验事实之一。它意味着方差不是常数——但也不是随机噪声，而是可预测的。",
    ),
    _c(
        id="ga-c3", concept="garch", dimension="conceptual", kind="choice", difficulty=2,
        stem="GARCH 相比 ARCH 多引入了什么？",
        options=(
            "A. 滞后的均值项",
            "B. 滞后的条件方差项（σ²_{t−1}）",
            "C. 外生解释变量",
            "D. 季节项",
        ),
        answer="B",
        explanation="ARCH(q) 只用过去 q 期的冲击平方；GARCH 再加过去的方差，用两个参数就能刻画长记忆，避免 q 很大。",
    ),
    _c(
        id="ga-m1", concept="garch", dimension="mathematical", kind="numeric", difficulty=3,
        stem="GARCH(1,1)：ω = 0.00001，α = 0.08，β = 0.90。长期（无条件）方差是多少？",
        answer="0.0005", tolerance=0.00005,
        explanation="ω/(1−α−β) = 0.00001/0.02 = 0.0005，对应长期波动率约 √0.0005 ≈ 2.2%。",
    ),
    _c(
        id="ga-m2", concept="garch", dimension="mathematical", kind="numeric", difficulty=2,
        stem="GARCH(1,1) 中 α = 0.08、β = 0.90。波动率的持续性（α+β）是多少？",
        answer="0.98", tolerance=0.005,
        explanation="0.98，非常接近 1——意味着冲击衰减得很慢，波动会持续很久。这也是 GARCH 能刻画「波动聚集」的原因。",
    ),
    _c(
        id="ga-m3", concept="garch", dimension="mathematical", kind="numeric", difficulty=3,
        stem="持续性为 0.98 时，一次波动冲击的半衰期约多少期？（用 ln(0.5)/ln(0.98)，保留一位小数）",
        answer="34.3", tolerance=1.0,
        explanation="ln(0.5)/ln(0.98) ≈ 34.3 期。若数据是日度，意味着一半的冲击要一个多月才消退——这就是波动预测能有效的原因。",
    ),
    _c(
        id="ga-a1", concept="garch", dimension="application", kind="choice", difficulty=2,
        stem="想检验收益率是否存在波动率聚集，最先该做什么？",
        options=(
            "A. 直接跑 GARCH(1,1)",
            "B. 先看残差平方的 ACF 或做 ARCH-LM / Ljung-Box 检验",
            "C. 做单位根检验",
            "D. 计算 R²",
        ),
        answer="B",
        explanation="波动聚集表现为「残差平方有自相关」。先确认这个前提，再上 GARCH；否则参数估计没有意义。",
    ),
    _c(
        id="ga-a2", concept="garch", dimension="application", kind="choice", difficulty=3,
        stem="估计出 α+β = 1.02，该怎么处理？",
        options=(
            "A. 正常，继续用",
            "B. 违反协方差平稳条件，长期方差无定义；应检查设定、考虑 IGARCH 或说明非平稳性",
            "C. 把 β 手动改成 0.9",
            "D. 改用 OLS",
        ),
        answer="B",
        explanation="α+β > 1 时方差会发散，GARCH 的长期均值不存在。这不是「参数估计得不好」，而是模型与数据不匹配。",
    ),
    _c(
        id="ga-a3", concept="garch", dimension="application", kind="choice", difficulty=3,
        stem="股价大跌之后的波动明显大于大涨之后同等幅度的波动。应选什么模型？",
        options=(
            "A. 标准 GARCH(1,1)",
            "B. EGARCH 或 TGARCH（GJR），它们允许正负冲击有不对称影响",
            "C. ARMA",
            "D. 固定效应模型",
        ),
        answer="B",
        explanation="这就是「杠杆效应」。对称的 GARCH 会把下跌后的高波动平均掉，低估风险——风险管理里这个偏差代价很大。",
    ),
    _c(
        id="ga-j1", concept="garch", dimension="judgment", kind="short", difficulty=2,
        stem="有同学说：「GARCH 模型能预测明天的收益率。」请评价。",
        rubric=(
            RubricPoint("GARCH 预测的是条件方差/波动率，不是收益方向", ("方差", "波动率", "不是方向")),
            RubricPoint("均值通常接近零且难以预测，这正是有效市场的表现", ("均值", "零", "难以预测")),
            RubricPoint("波动率预测可用于风险度量（VaR、期权定价），不是择时", ("VaR", "风险", "期权")),
        ),
        explanation="能预测「有多剧烈」不等于能预测「涨还是跌」。把 GARCH 当择时工具是最常见的误解。",
        misconception="correlation_causal",
    ),
    _c(
        id="ga-j2", concept="garch", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「时间序列有异方差，用稳健标准误就行了，不用建 GARCH。」请评价。",
        rubric=(
            RubricPoint("稳健标准误只修正推断，不刻画方差的动态结构", ("只修正", "推断", "不刻画")),
            RubricPoint("若目标是波动率预测或风险度量，必须建模条件方差", ("预测", "风险", "VaR", "条件方差")),
            RubricPoint("两者可以并用：均值方程用稳健标准误，方差方程用 GARCH", ("并用", "均值方程", "方差方程")),
        ),
        explanation="这是两种不同目的：稳健标准误让 t 检验不被异方差骗；GARCH 让「明天的波动有多大」变得可预测。目标不同，工具不同。",
        misconception="hetero_biased",
    ),
    _c(
        id="ga-j3", concept="garch", dimension="judgment", kind="choice", difficulty=2,
        stem="关于 GARCH(1,1) 的地位，比较准确的说法是？",
        options=(
            "A. 它总是最优模型",
            "B. 它是实务中的默认起点：参数少、易估、通常够用，但仍需检验残差与不对称性",
            "C. 它只适用于股票",
            "D. 它不需要任何假设",
        ),
        answer="B",
        explanation="GARCH(1,1) 之所以流行，是因为两个参数就抓住了大部分波动动态。但「够用」要靠诊断支撑，不是默认成立。",
    ),
    # ---------------------------------------------------------------- 补库：基础四概念
    _c(
        id="ols-c4", concept="ols", dimension="conceptual", kind="choice", difficulty=2,
        stem="在 Gauss-Markov 假设下，OLS 被称为 BLUE。这里的「B」指的是什么？",
        options=(
            "A. 在所有线性无偏估计量中方差最小",
            "B. 系数一定统计显著",
            "C. 残差一定服从正态分布",
            "D. 模型一定没有遗漏变量",
        ),
        answer="A",
        explanation="BLUE = Best Linear Unbiased Estimator。「最优」指在线性无偏这一类估计量里方差最小；"
        "它不保证显著，也不要求残差正态。",
    ),
    _c(
        id="ols-m4", concept="ols", dimension="mathematical", kind="numeric", difficulty=2,
        stem="某回归的 R² = 0.36，因变量方差为 25。残差方差的估计是多少？",
        answer="16", tolerance=0.01,
        explanation="R² = 1 − 残差方差/因变量方差，所以残差方差 = (1 − 0.36) × 25 = 16。",
    ),
    _c(
        id="ols-a4", concept="ols", dimension="application", kind="choice", difficulty=2,
        stem="你只关心 x 对 y 的平均影响，数据存在明显异方差。最直接的估计策略是？",
        options=(
            "A. 仍用 OLS，但改用异方差稳健标准误",
            "B. 删掉波动大的样本再跑 OLS",
            "C. 对 y 取对数就一定解决",
            "D. 改用工具变量",
        ),
        answer="A",
        explanation="异方差不影响 OLS 系数的一致性，只影响标准误和推断；稳健标准误是最直接的处理。"
        "删样本会改变总体，取对数会改变模型含义。",
    ),
    _c(
        id="ols-j4", concept="ols", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「R² = 0.9，说明这个模型已经能拿来做政策预测。」请评价。",
        rubric=(
            RubricPoint("R² 只说明样本内拟合，不说明因果或外部效度", ("样本内", "拟合", "因果", "外部")),
            RubricPoint("政策预测需要样本外验证与结构稳定性", ("样本外", "稳定", "结构", "预测")),
            RubricPoint("高 R² 可能来自过拟合、趋势或遗漏变量", ("过拟合", "趋势", "遗漏", "变量")),
        ),
        explanation="拟合好不等于预测准，更不等于能指导政策。政策预测要看样本外表现、结构变化和识别是否成立。",
        misconception="r2_goodness",
    ),
    _c(
        id="asm-c4", concept="assumptions", dimension="conceptual", kind="choice", difficulty=2,
        stem="以下哪一项不是经典线性回归的必需假设？",
        options=(
            "A. 误差同方差",
            "B. 误差无自相关",
            "C. 解释变量与误差项不相关",
            "D. 因变量服从正态分布",
        ),
        answer="D",
        explanation="正态性只用于小样本的精确推断；大样本下 OLS 依中心极限定理渐近正态。"
        "同方差、无自相关、外生性才直接影响估计与推断。",
    ),
    _c(
        id="asm-m4", concept="assumptions", dimension="mathematical", kind="numeric", difficulty=2,
        stem="样本量 n = 53，模型含截距和 2 个解释变量，残差平方和为 98。残差方差 s² 是多少？",
        answer="1.96", tolerance=0.01,
        explanation="残差自由度 = 53 − 3 = 50，s² = 98 / 50 = 1.96。",
    ),
    _c(
        id="asm-a4", concept="assumptions", dimension="application", kind="choice", difficulty=2,
        stem="残差图显示方差随拟合值增大，且样本量很大。最合适的处理是？",
        options=(
            "A. 忽略，因为大样本下 OLS 一定没问题",
            "B. 用稳健标准误，并检查对数或加权等设定",
            "C. 直接删掉方差大的观测",
            "D. 改用随机效应",
        ),
        answer="B",
        explanation="大样本不能修复异方差对推断的影响；稳健标准误先保证推断可信，再检查函数形式是否需要调整。",
    ),
    _c(
        id="asm-j4", concept="assumptions", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「样本量足够大，同方差和线性假设都可以不管。」请评价。",
        rubric=(
            RubricPoint("外生性/内生性不能靠样本量解决", ("外生", "内生", "样本量")),
            RubricPoint("异方差、自相关会让标准误和 t 值失真", ("异方差", "自相关", "标准误")),
            RubricPoint("函数形式与测量误差仍需论证", ("函数形式", "测量误差")),
        ),
        explanation="大样本只保证某些渐近性质，救不了内生性，也不会自动修正错误的函数形式或测量误差。",
    ),
    _c(
        id="se-c4", concept="se", dimension="conceptual", kind="choice", difficulty=2,
        stem="标准误描述的是？",
        options=(
            "A. 系数估计量的抽样波动",
            "B. 系数的经济重要性",
            "C. 因变量的标准差",
            "D. 模型的拟合优度",
        ),
        answer="A",
        explanation="标准误是估计量的抽样标准差：重新抽样时系数会跳动多少。它衡量精度，不衡量效应大小。",
    ),
    _c(
        id="se-m4", concept="se", dimension="mathematical", kind="numeric", difficulty=1,
        stem="某系数估计为 0.8，标准误为 0.2。t 值是多少？",
        answer="4", tolerance=0.001,
        explanation="t = 系数 / 标准误 = 0.8 / 0.2 = 4。",
    ),
    _c(
        id="se-a4", concept="se", dimension="application", kind="choice", difficulty=3,
        stem="面板数据按行业聚类只有 8 个行业。最合适的做法是？",
        options=(
            "A. 照常用聚类标准误，不在文中说明",
            "B. 报告聚类数偏少，并用 wild cluster bootstrap 或谨慎解释",
            "C. 改成普通标准误",
            "D. 删掉行业变量",
        ),
        answer="B",
        explanation="聚类数很少时，聚类标准误本身会偏小。应说明这一限制，并用 bootstrap 或更保守的推断复核。",
        misconception="cluster_fix",
    ),
    _c(
        id="se-j4", concept="se", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「标准误小，说明效应很大。」请评价。",
        rubric=(
            RubricPoint("标准误衡量精度，不衡量效应大小", ("精度", "不衡量", "效应大小")),
            RubricPoint("应看系数大小与置信区间", ("系数", "置信区间", "大小")),
            RubricPoint("统计显著不等于经济重要", ("经济", "显著", "重要")),
        ),
        explanation="标准误小只说明估计得准，不代表效应大或重要。效应大小要看系数和置信区间，重要性还要结合经济含义。",
        misconception="pvalue_effect",
    ),
    _c(
        id="p-c4", concept="pvalue", dimension="conceptual", kind="choice", difficulty=2,
        stem="p = 0.03 的准确含义是？",
        options=(
            "A. 原假设为真的概率是 3%",
            "B. 在原假设下，出现至少这么极端结果的概率是 3%",
            "C. 备择假设为真的概率是 97%",
            "D. 效应大小是 3%",
        ),
        answer="B",
        explanation="p 值是「原假设成立时，观测到当前或更极端结果的概率」，不是原假设为真的概率，也不衡量效应大小。",
        misconception="pvalue_null",
    ),
    _c(
        id="p-m4", concept="pvalue", dimension="mathematical", kind="numeric", difficulty=2,
        stem="双侧检验中 t 统计量约为 1.96，自由度很大。p 值大约是多少？",
        answer="0.05", tolerance=0.005,
        explanation="标准正态分布下，1.96 对应的双侧尾部概率约为 5%。",
    ),
    _c(
        id="p-a4", concept="pvalue", dimension="application", kind="choice", difficulty=3,
        stem="你同时检验了 20 个假设，其中 1 个 p = 0.04。最合适的做法是？",
        options=(
            "A. 直接把这个结果当成显著发现",
            "B. 考虑多重检验校正，并报告全部检验",
            "C. 再跑几次直到更多结果显著",
            "D. 删掉不显著的检验",
        ),
        answer="B",
        explanation="检验次数越多，偶然出现 p < 0.05 的概率越大。应做 Bonferroni / FDR 等校正，并完整报告检验集合。",
        misconception="p_hacking",
    ),
    _c(
        id="p-j4", concept="pvalue", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「p < 0.05 就说明结果重要。」请评价。",
        rubric=(
            RubricPoint("统计显著不等于经济重要", ("统计显著", "经济", "重要")),
            RubricPoint("要看系数大小与置信区间", ("系数", "置信区间", "大小")),
            RubricPoint("多重检验与 p-hacking 会制造假显著", ("多重", "p-hacking", "挑选")),
        ),
        explanation="显著性回答「是否可能只是噪声」，不回答「效应有多大、值不值得关心」。",
        misconception="pvalue_effect",
    ),
    # ---------------------------------------------------------------- 补库：诊断四概念
    _c(
        id="r2-c4", concept="r2", dimension="conceptual", kind="choice", difficulty=2,
        stem="调整 R² 与 R² 的关系，哪一句正确？",
        options=(
            "A. 调整 R² 一定大于 R²",
            "B. 调整 R² 不会大于 R²，并对新增变量做惩罚",
            "C. 两者在任何模型里都相等",
            "D. 调整 R² 只适用于时间序列",
        ),
        answer="B",
        explanation="调整 R² 用自由度修正，加入无贡献的变量时它会下降；因此不会大于 R²，也更适合比较不同变量数的模型。",
        misconception="r2_goodness",
    ),
    _c(
        id="r2-m4", concept="r2", dimension="mathematical", kind="numeric", difficulty=2,
        stem="某回归的总平方和 SST = 200，残差平方和 SSE = 80。R² 是多少？",
        answer="0.6", tolerance=0.005,
        explanation="R² = 1 − SSE/SST = 1 − 80/200 = 0.6。",
    ),
    _c(
        id="r2-a4", concept="r2", dimension="application", kind="choice", difficulty=2,
        stem="比较两个嵌套模型时，增加变量后 R² 必然上升。应该看什么？",
        options=(
            "A. 只看 R² 的大小",
            "B. 调整 R² 与嵌套模型的 F 检验",
            "C. 只看新增变量是否显著",
            "D. 只看样本量",
        ),
        answer="B",
        explanation="R² 对新增变量没有惩罚，不能用来比较变量数不同的模型；调整 R² 和 F 检验才对应「多出来的变量是否值得」。",
        misconception="r2_goodness",
    ),
    _c(
        id="r2-j4", concept="r2", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「R² 很低，说明这些变量之间没有关系。」请评价。",
        rubric=(
            RubricPoint("R² 低可能只是因为噪声大或关系非线性", ("噪声", "非线性", "误差")),
            RubricPoint("要看系数显著性、置信区间与经济意义", ("系数", "显著", "置信区间", "经济")),
            RubricPoint("面板固定效应要看组内 R²，不能拿混合 R² 比较", ("组内", "固定效应", "混合")),
        ),
        explanation="R² 是拟合比例，不是关系存在与否的判据；低 R² 在个体数据里很常见，仍可能有重要且显著的系数。",
        misconception="r2_goodness",
    ),
    _c(
        id="het-c4", concept="hetero", dimension="conceptual", kind="choice", difficulty=2,
        stem="异方差对 OLS 估计的影响是？",
        options=(
            "A. 系数有偏，方向不确定",
            "B. 系数仍无偏，但常规标准误不可靠",
            "C. 系数和标准误都无偏",
            "D. 模型无法估计",
        ),
        answer="B",
        explanation="异方差违反同方差假设，影响的是标准误和 t 检验；系数本身仍无偏、一致。",
        misconception="hetero_biased",
    ),
    _c(
        id="het-m4", concept="hetero", dimension="mathematical", kind="choice", difficulty=2,
        stem="White 检验的 p 值为 0.02。在 5% 水平下应如何判断？",
        options=(
            "A. 接受同方差假设",
            "B. 拒绝同方差，存在异方差迹象",
            "C. 证明系数有偏",
            "D. 说明样本量太小",
        ),
        answer="B",
        explanation="White 检验的原假设是同方差；p = 0.02 < 0.05，拒绝同方差。但它只说明方差不恒定，不说明系数有偏。",
        misconception="hetero_biased",
    ),
    _c(
        id="het-a4", concept="hetero", dimension="application", kind="choice", difficulty=3,
        stem="横截面收入数据异方差明显，且样本量不大。最合适的做法是？",
        options=(
            "A. 用普通标准误，反正系数无偏",
            "B. 用 HC1/HC3 稳健标准误，并检查函数形式",
            "C. 直接删掉高收入样本",
            "D. 改用固定效应",
        ),
        answer="B",
        explanation="小样本下 HC1/HC3 比普通标准误更可靠；同时检查对数或二次项，避免把函数形式误设当成异方差。",
        misconception="hetero_biased",
    ),
    _c(
        id="het-j4", concept="hetero", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「用了稳健标准误，异方差问题就彻底解决了。」请评价。",
        rubric=(
            RubricPoint("稳健标准误只修正推断，不改变系数", ("只修正", "推断", "不改变", "系数")),
            RubricPoint("系数仍可能因函数形式或遗漏变量而偏", ("函数形式", "遗漏", "有偏")),
            RubricPoint("预测区间与加权最小二乘是另一类问题", ("预测", "加权", "WLS")),
        ),
        explanation="稳健标准误让 t 检验在异方差下可信，但不会修正模型设定错误，也不会让预测区间变准。",
        misconception="hetero_biased",
    ),
    _c(
        id="ac-c4", concept="autocorr", dimension="conceptual", kind="choice", difficulty=2,
        stem="Durbin-Watson 统计量接近 2，通常说明？",
        options=(
            "A. 存在完全正自相关",
            "B. 没有明显的一阶自相关迹象",
            "C. 异方差严重",
            "D. 存在多重共线性",
        ),
        answer="B",
        explanation="DW 的取值范围约为 0–4，接近 2 表示残差没有明显的一阶自相关；接近 0 是正自相关，接近 4 是负自相关。",
    ),
    _c(
        id="ac-m4", concept="autocorr", dimension="mathematical", kind="choice", difficulty=2,
        stem="某时间序列回归的 DW = 0.8。最可能的判断是？",
        options=(
            "A. 残差存在正自相关",
            "B. 残差存在负自相关",
            "C. 残差无自相关",
            "D. 存在异方差",
        ),
        answer="A",
        explanation="DW 明显小于 2，落在正自相关区间；这会低估标准误、放大 t 值。",
    ),
    _c(
        id="ac-a4", concept="autocorr", dimension="application", kind="choice", difficulty=2,
        stem="企业面板中同一企业多年的误差项相关。最合适的标准误处理是？",
        options=(
            "A. 普通标准误",
            "B. 按企业聚类",
            "C. 按年份聚类",
            "D. 删除重复年份",
        ),
        answer="B",
        explanation="误差在个体内部相关时，应按个体（企业）聚类；按年份聚类处理的是同期截面相关，不是这个问题。",
    ),
    _c(
        id="ac-j4", concept="autocorr", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「在回归里加一个滞后因变量，自相关就消失了。」请评价。",
        rubric=(
            RubricPoint("滞后因变量可能带来 Nickell 偏误（短面板）", ("Nickell", "偏误", "短面板")),
            RubricPoint("加完后仍要检验残差自相关", ("检验", "残差", "自相关")),
            RubricPoint("面板应配合聚类或 Newey-West 标准误", ("聚类", "Newey", "标准误")),
        ),
        explanation="加滞后项是建模选择，不是自相关的通用解药；它可能引入新偏误，也需要重新检验残差。",
    ),
    _c(
        id="mc-c4", concept="multicollinearity", dimension="conceptual", kind="choice", difficulty=2,
        stem="完全共线时，回归会发生什么？",
        options=(
            "A. 系数仍可单独识别，只是标准误大",
            "B. 无法单独识别共线变量的系数",
            "C. R² 一定为 0",
            "D. 样本量自动减少",
        ),
        answer="B",
        explanation="完全共线意味着设计矩阵不满秩，系数有无穷多组解，软件只能删掉一个或报错。",
        misconception="multicollinearity_drop",
    ),
    _c(
        id="mc-m4", concept="multicollinearity", dimension="mathematical", kind="numeric", difficulty=2,
        stem="某解释变量的 VIF = 10。它对其余解释变量回归的 R² 是多少？",
        answer="0.9", tolerance=0.005,
        explanation="VIF = 1/(1 − R²)，所以 R² = 1 − 1/10 = 0.9。",
    ),
    _c(
        id="mc-a4", concept="multicollinearity", dimension="application", kind="choice", difficulty=3,
        stem="两个控制变量的 VIF 达到 15，但核心系数显著且稳定。最合适的做法是？",
        options=(
            "A. 立刻删掉一个控制变量",
            "B. 保留并说明共线不影响核心变量，必要时合并或降维",
            "C. 改用工具变量",
            "D. 忽略所有诊断结果",
        ),
        answer="B",
        explanation="共线主要抬高相关变量的方差，不一定伤害核心系数。先看核心结果是否稳定，再决定合并、降维或保留。",
        misconception="multicollinearity_drop",
    ),
    _c(
        id="mc-j4", concept="multicollinearity", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「多重共线性会让系数有偏，所以必须删变量。」请评价。",
        rubric=(
            RubricPoint("共线通常不导致偏误，而是增大方差", ("不导致", "偏误", "方差", "无偏")),
            RubricPoint("共线对预测的影响通常小于对系数解释的影响", ("预测", "解释")),
            RubricPoint("不要盲目删变量，先判断理论角色与稳定性", ("理论", "稳定", "不要", "删")),
        ),
        explanation="共线的代价是「分不清谁在起作用」，不是「系数系统性偏离」。删错变量反而可能引入遗漏变量偏误。",
        misconception="multicollinearity_drop",
    ),
    # ---------------------------------------------------------------- 补库：面板与内生性
    _c(
        id="end-c4", concept="endogeneity", dimension="conceptual", kind="choice", difficulty=2,
        stem="解释变量存在经典随机测量误差时，OLS 系数通常会？",
        options=(
            "A. 被高估",
            "B. 向 0 衰减",
            "C. 保持无偏",
            "D. 标准误变小",
        ),
        answer="B",
        explanation="经典测量误差相当于把真实变量的一部分变异换成了噪声，导致衰减偏误（attenuation bias），系数被拉向 0。",
    ),
    _c(
        id="end-m4", concept="endogeneity", dimension="mathematical", kind="numeric", difficulty=2,
        stem="遗漏变量模型中，Var(x) = 6，Cov(x, u) = 1.5。遗漏变量偏误是多少？",
        answer="0.25", tolerance=0.001,
        explanation="偏误 = Cov(x,u)/Var(x) = 1.5/6 = 0.25。",
    ),
    _c(
        id="end-a4", concept="endogeneity", dimension="application", kind="choice", difficulty=3,
        stem="你担心 x 与 y 之间存在反向因果。最直接的识别策略是？",
        options=(
            "A. 多加控制变量",
            "B. 找外生冲击、工具变量或政策断点",
            "C. 提高模型 R²",
            "D. 改用随机效应",
        ),
        answer="B",
        explanation="反向因果不能靠「控制更多可观测变量」解决；需要外生变异来源，如政策冲击、IV 或断点。",
    ),
    _c(
        id="end-j4", concept="endogeneity", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「IV 估计显著，就证明 x 对 y 有因果影响。」请评价。",
        rubric=(
            RubricPoint("工具外生性/排除性无法用数据直接检验", ("外生", "排除", "无法检验")),
            RubricPoint("弱工具会让 2SLS 有偏且不可靠", ("弱工具", "第一阶段", "F")),
            RubricPoint("2SLS 估的是受工具影响的局部效应（LATE）", ("LATE", "局部", "不是全部")),
        ),
        explanation="IV 的因果解释依赖「工具只通过 x 影响 y」这一无法直接检验的假设；显著只是必要证据，不是证明。",
        misconception="correlation_causal",
    ),
    _c(
        id="fe-c4", concept="fe", dimension="conceptual", kind="choice", difficulty=2,
        stem="固定效应估计系数时，主要利用的是哪部分变异？",
        options=(
            "A. 个体之间的组间变异",
            "B. 同一个体内部的组内变异",
            "C. 因变量的总变异",
            "D. 时间趋势的变异",
        ),
        answer="B",
        explanation="个体固定效应先把每个观测减去该个体的均值，只剩组内变异；组间差异被个体效应吸收。",
    ),
    _c(
        id="fe-m4", concept="fe", dimension="mathematical", kind="numeric", difficulty=3,
        stem="N = 100、T = 5 的面板，用 LSDV 表示个体固定效应并保留截距。需要多少个个体虚拟变量？",
        answer="99", tolerance=0.001,
        explanation="N 个个体加截距会完全共线，所以只放 N − 1 = 99 个虚拟变量，剩下一个作为参照组。",
    ),
    _c(
        id="fe-a4", concept="fe", dimension="application", kind="choice", difficulty=3,
        stem="核心解释变量的组内变异只占总变异的 3%，固定效应下系数不显著。最合适的做法是？",
        options=(
            "A. 直接下结论说没有影响",
            "B. 报告组内变异不足，考虑 RE/组间证据并解释识别来源",
            "C. 去掉固定效应，改用 OLS 让结果显著",
            "D. 换一个因变量",
        ),
        answer="B",
        explanation="不显著可能只是「组内没剩多少变异」。应说明识别来源，比较 RE/组间结果，而不是为了显著性换模型。",
    ),
    _c(
        id="fe-j4", concept="fe", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「固定效应下时间不变变量的系数估不出来，说明它对 y 没有影响。」请评价。",
        rubric=(
            RubricPoint("被吸收不等于没有影响，只说明组内无法识别", ("吸收", "不等于", "无法识别", "组内")),
            RubricPoint("它的影响可能体现在组间差异上", ("组间", "差异", "个体")),
            RubricPoint("可用 RE、Mundlak 或分组比较补充证据", ("随机效应", "RE", "Mundlak", "分组")),
        ),
        explanation="固定效应扔掉的是组间信息；一个变量不随时间变化，不代表它在个体之间不重要。",
        misconception="fe_endogeneity",
    ),
    _c(
        id="re-c4", concept="re", dimension="conceptual", kind="choice", difficulty=2,
        stem="随机效应模型的核心假设是？",
        options=(
            "A. 个体效应与解释变量相关",
            "B. 个体效应与解释变量不相关",
            "C. 个体效应一定为 0",
            "D. 个体效应随时间变化",
        ),
        answer="B",
        explanation="RE 把个体效应当成随机误差的一部分，要求它与解释变量不相关；否则估计会有偏。",
    ),
    _c(
        id="re-m4", concept="re", dimension="mathematical", kind="choice", difficulty=2,
        stem="Hausman 检验的 p 值为 0.02。在 5% 水平下应优先选择？",
        options=(
            "A. 随机效应",
            "B. 固定效应",
            "C. 混合 OLS",
            "D. 无法判断",
        ),
        answer="B",
        explanation="Hausman 的原假设是「RE 一致」；p = 0.02 拒绝它，说明个体效应与解释变量相关，应选 FE。",
    ),
    _c(
        id="re-a4", concept="re", dimension="application", kind="choice", difficulty=3,
        stem="随机效应的 theta 估计接近 1，说明？",
        options=(
            "A. RE 与 FE 的结果会接近",
            "B. RE 完全无效",
            "C. 存在严重异方差",
            "D. 样本量太小",
        ),
        answer="A",
        explanation="theta 衡量 RE 对组内变换的权重；接近 1 时 RE 近似 FE，两者系数通常很接近。",
    ),
    _c(
        id="re-j4", concept="re", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「Hausman 检验不拒绝，就一定要用随机效应。」请评价。",
        rubric=(
            RubricPoint("不拒绝可能只是检验功效不足", ("功效", "样本", "不拒绝")),
            RubricPoint("还要看理论：个体效应是否可能与解释变量相关", ("理论", "相关", "个体效应")),
            RubricPoint("Mundlak/相关随机效应是更稳健的补充", ("Mundlak", "相关随机效应", "稳健")),
        ),
        explanation="Hausman 不拒绝只是「没有证据反对 RE」，不是「RE 一定对」；样本小或方差大时尤其要谨慎。",
    ),
    _c(
        id="pan-c4", concept="panel", dimension="conceptual", kind="choice", difficulty=2,
        stem="非平衡面板一定会导致估计偏误吗？",
        options=(
            "A. 一定",
            "B. 不一定，取决于缺失机制与估计方法",
            "C. 只要用固定效应就一定没问题",
            "D. 只能删成平衡面板",
        ),
        answer="B",
        explanation="非平衡本身不是偏误来源；若缺失与结果或解释变量相关，才可能选择性偏误。先看缺失机制，再决定方法。",
    ),
    _c(
        id="pan-m4", concept="panel", dimension="mathematical", kind="numeric", difficulty=1,
        stem="N = 50、T = 4 的平衡面板共有多少条观测？",
        answer="200", tolerance=0.001,
        explanation="平衡面板观测数 = N × T = 50 × 4 = 200。",
    ),
    _c(
        id="pan-a4", concept="panel", dimension="application", kind="choice", difficulty=3,
        stem="面板数据有 30% 的缺失，最应该先做什么？",
        options=(
            "A. 直接删掉所有缺失行",
            "B. 检查缺失机制与样本损失，再决定处理方式",
            "C. 用均值填补后直接跑",
            "D. 改成横截面",
        ),
        answer="B",
        explanation="先判断缺失是随机还是与结果相关，以及删掉后会损失哪些个体/时期；处理方式取决于机制，不是默认删行。",
        misconception="dropna_ok",
    ),
    _c(
        id="pan-j4", concept="panel", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「只要用了面板数据，遗漏变量问题就自动解决了。」请评价。",
        rubric=(
            RubricPoint("固定效应只控制不随时间变化的遗漏变量", ("不随时间", "时变", "固定效应")),
            RubricPoint("随时间变化的遗漏变量、反向因果仍在", ("时变", "反向因果", "遗漏")),
            RubricPoint("仍需要识别策略或稳健性论证", ("识别", "工具变量", "冲击", "稳健")),
        ),
        explanation="面板的最大优势是控制个体异质性，但它不是万能识别器；时变遗漏和反向因果仍然要处理。",
        misconception="fe_endogeneity",
    ),
    # ---------------------------------------------------------------- 补库：识别与时序
    _c(
        id="iv-c4", concept="iv", dimension="conceptual", kind="choice", difficulty=2,
        stem="一个合格的工具变量必须同时满足哪两个条件？",
        options=(
            "A. 与内生变量相关，且与误差项不相关",
            "B. 与因变量相关，且与内生变量不相关",
            "C. 与误差项相关，且与因变量不相关",
            "D. 只要与内生变量相关即可",
        ),
        answer="A",
        explanation="相关性保证第一阶段可识别，外生性（排除性）保证工具只通过内生变量影响结果；缺一不可。",
    ),
    _c(
        id="iv-m4", concept="iv", dimension="mathematical", kind="choice", difficulty=2,
        stem="2SLS 的第一阶段 F 统计量只有 8。最可能的问题是？",
        options=(
            "A. 弱工具变量",
            "B. 过度识别",
            "C. 严重异方差",
            "D. 样本量太大",
        ),
        answer="A",
        explanation="第一阶段 F 偏低说明工具与内生变量相关性弱；弱工具会让 2SLS 有偏，且对推断不可靠。",
    ),
    _c(
        id="iv-a4", concept="iv", dimension="application", kind="choice", difficulty=3,
        stem="2SLS 与 OLS 的系数差异很大。最应该先检查什么？",
        options=(
            "A. 工具外生性、弱工具问题，并解释 LATE",
            "B. 直接采用 2SLS，不再讨论",
            "C. 删掉所有控制变量",
            "D. 改用随机效应",
        ),
        answer="A",
        explanation="差异大可能是内生性被修正，也可能是工具不外生或太弱。要同时检查排除性、第一阶段强度和 LATE 的解释范围。",
    ),
    _c(
        id="iv-j4", concept="iv", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「工具变量只要和内生变量相关，就是一个好工具。」请评价。",
        rubric=(
            RubricPoint("还必须满足外生性/排除性：只通过内生变量影响 y", ("外生", "排除", "只通过")),
            RubricPoint("弱工具会让估计有偏且不可靠", ("弱工具", "第一阶段", "F")),
            RubricPoint("工具多时要做过度识别检验", ("过度识别", "Sargan", "Hansen")),
        ),
        explanation="相关性只是第一道门槛；工具最大的风险恰恰是「相关但不外生」，而这一条无法用数据直接证明。",
        misconception="correlation_causal",
    ),
    _c(
        id="did-c4", concept="did", dimension="conceptual", kind="choice", difficulty=2,
        stem="双重差分的核心识别假设是？",
        options=(
            "A. 处理组和对照组的水平相同",
            "B. 没有处理时，两组的趋势相同（平行趋势）",
            "C. 处理组与对照组样本量相同",
            "D. 政策必须随机分配",
        ),
        answer="B",
        explanation="DID 用对照组的变化作为处理组的反事实；只有当两组在政策前趋势平行时，这个反事实才成立。",
    ),
    _c(
        id="did-m4", concept="did", dimension="mathematical", kind="numeric", difficulty=2,
        stem="处理组政策前均值为 10、政策后为 14；对照组政策前为 9、政策后为 11。DID 估计是多少？",
        answer="2", tolerance=0.001,
        explanation="DID = (14 − 10) − (11 − 9) = 4 − 2 = 2。",
    ),
    _c(
        id="did-a4", concept="did", dimension="application", kind="choice", difficulty=3,
        stem="政策在不同地区分批实施，处理时点不一致。最合适的做法是？",
        options=(
            "A. 仍然只做简单的两期 DID",
            "B. 用事件研究或异质性处理效应估计量",
            "C. 删掉晚期处理的地区",
            "D. 改用横截面 OLS",
        ),
        answer="B",
        explanation="分批实施下，简单的 2×2 DID 会把不同相对期的效应混在一起；事件研究或 Callaway-Sant'Anna 一类方法更合适。",
    ),
    _c(
        id="did-j4", concept="did", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「DID 系数显著，就证明政策有效。」请评价。",
        rubric=(
            RubricPoint("平行趋势不成立时，DID 会政策前差异算成效应", ("平行趋势", "趋势", "前置")),
            RubricPoint("同期混杂政策与溢出效应会污染估计", ("混杂", "溢出", "同期")),
            RubricPoint("预期效应/提前反应也会破坏识别", ("预期", "提前", "反应")),
        ),
        explanation="显著只是「处理后差异变了」，要把它解释成政策效应，必须排除趋势差异、混杂政策和预期反应。",
        misconception="correlation_causal",
    ),
    _c(
        id="ur-c4", concept="unitroot", dimension="conceptual", kind="choice", difficulty=2,
        stem="单位根过程的一个关键特征是？",
        options=(
            "A. 冲击只影响当期",
            "B. 冲击具有持久性，方差随时间增长",
            "C. 序列一定围绕固定均值波动",
            "D. 序列一定可预测",
        ),
        answer="B",
        explanation="单位根（I(1)）序列的冲击不会自动消失，方差随 t 增长，水平回归容易产生伪相关。",
    ),
    _c(
        id="ur-m4", concept="unitroot", dimension="mathematical", kind="choice", difficulty=2,
        stem="ADF 检验不能拒绝单位根。下一步最合适的是？",
        options=(
            "A. 直接在水平上做回归",
            "B. 差分或检验协整关系",
            "C. 加更多控制变量",
            "D. 改用固定效应",
        ),
        answer="B",
        explanation="不拒绝单位根意味着水平序列可能非平稳；应差分后再建模，或检验是否存在协整。",
    ),
    _c(
        id="ur-a4", concept="unitroot", dimension="application", kind="choice", difficulty=3,
        stem="两个 I(1) 序列做水平回归，R² 高达 0.95。最应该担心什么？",
        options=(
            "A. 伪回归",
            "B. 异方差",
            "C. 多重共线性",
            "D. 样本量太小",
        ),
        answer="A",
        explanation="两个非平稳序列即使无关，也可能因共同趋势得到高 R² 和显著 t 值，这是伪回归；先检验协整。",
    ),
    _c(
        id="ur-j4", concept="unitroot", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「差分后回归显著，就说明存在真实关系。」请评价。",
        rubric=(
            RubricPoint("过度差分可能引入负自相关，损失长期信息", ("过度差分", "负自相关", "长期")),
            RubricPoint("若存在协整，水平/误差修正模型更合适", ("协整", "误差修正", "ECM")),
            RubricPoint("显著之外还要看经济含义与设定检验", ("经济", "设定", "检验")),
        ),
        explanation="差分不是万能药；它改变了解释对象（短期变化），也可能丢掉长期关系。",
    ),
    _c(
        id="ev-c4", concept="event", dimension="conceptual", kind="choice", difficulty=2,
        stem="事件研究里，政策前各期系数的主要用途是？",
        options=(
            "A. 检验平行趋势和预期效应",
            "B. 提高模型 R²",
            "C. 直接计算政策效应",
            "D. 消除异方差",
        ),
        answer="A",
        explanation="政策前系数应接近 0；若显著偏离，说明两组在政策前就有不同趋势，或存在提前反应。",
    ),
    _c(
        id="ev-m4", concept="event", dimension="mathematical", kind="numeric", difficulty=2,
        stem="事件研究以相对期 −1 为基期。该期的系数是多少？",
        answer="0", tolerance=0.001,
        explanation="基期被固定为 0，其他各期系数都相对它解释；基期本身不进入估计。",
    ),
    _c(
        id="ev-a4", concept="event", dimension="application", kind="choice", difficulty=3,
        stem="事件窗口内还发生了另一项同时影响结果的政策。最合适的做法是？",
        options=(
            "A. 忽略它，继续用原窗口",
            "B. 排除混杂事件、加入控制或做稳健性检验",
            "C. 把窗口拉得更大",
            "D. 改用横截面 OLS",
        ),
        answer="B",
        explanation="同期混杂政策会让估计把它的效应算到目标事件上；应通过样本排除、控制变量或安慰剂检验处理。",
    ),
    _c(
        id="ev-j4", concept="event", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「事件后各期系数显著，就说明政策产生了持续效应。」请评价。",
        rubric=(
            RubricPoint("先看前置期是否接近 0，平行趋势是否成立", ("前置", "平行趋势", "0")),
            RubricPoint("同期混杂事件和预期反应会污染系数", ("混杂", "预期", "同期")),
            RubricPoint("持续效应还要看衰减形态与窗口选择", ("衰减", "窗口", "持续")),
        ),
        explanation="事件后显著只是时间路径的一部分；没有前置期和混杂检查，不能直接读成政策效应。",
        misconception="correlation_causal",
    ),
    # ---------------------------------------------------------------- 补库：进阶方法
    _c(
        id="fm-c4", concept="fm", dimension="conceptual", kind="choice", difficulty=2,
        stem="Fama-MacBeth 两步回归主要处理哪一类问题？",
        options=(
            "A. 个体固定效应",
            "B. 截面相关与时变风险溢价",
            "C. 异方差",
            "D. 测量误差",
        ),
        answer="B",
        explanation="FM 先逐期做横截面回归，再对系数序列取平均；它关注的是每期风险价格，以及不同期之间的独立性。",
    ),
    _c(
        id="fm-m4", concept="fm", dimension="mathematical", kind="choice", difficulty=2,
        stem="Fama-MacBeth 第二阶段的标准误通常按什么计算？",
        options=(
            "A. 月度系数的时序标准差除以 √T",
            "B. 横截面回归的普通标准误",
            "C. 固定效应标准误",
            "D. 不需要标准误",
        ),
        answer="A",
        explanation="第二阶段把每期系数当成一个样本点，标准误由其时序标准差除以 √T 得到；这正是 FM 修正截面相关的关键。",
    ),
    _c(
        id="fm-a4", concept="fm", dimension="application", kind="choice", difficulty=3,
        stem="Fama-MacBeth 与 Pooled OLS 的结果差异很大。最该先检查什么？",
        options=(
            "A. 截面相关、分组方式与样本期",
            "B. 直接删掉控制变量",
            "C. 改用随机效应",
            "D. 提高 R²",
        ),
        answer="A",
        explanation="差异可能来自截面相关、每期样本构成或风险因子的定义；先确认这些，再判断哪种设定对应你的研究问题。",
    ),
    _c(
        id="fm-j4", concept="fm", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「用了 Fama-MacBeth，就不用担心内生性了。」请评价。",
        rubric=(
            RubricPoint("FM 主要处理截面相关和时变风险价格", ("截面相关", "风险价格", "时序")),
            RubricPoint("遗漏变量、反向因果仍然存在", ("遗漏", "反向因果", "内生")),
            RubricPoint("系数解释仍依赖因子与误差不相关", ("因子", "误差", "不相关", "识别")),
        ),
        explanation="FM 是一种推断与 averaging 方法，不是识别策略；它不会替你解决「x 为什么外生」。",
    ),
    _c(
        id="ld-c4", concept="ldv", dimension="conceptual", kind="choice", difficulty=2,
        stem="Logit 模型中，解释变量的系数表示？",
        options=(
            "A. 概率的绝对变化",
            "B. 对数几率的变化",
            "C. 边际效应",
            "D. 拟合优度",
        ),
        answer="B",
        explanation="Logit 是 log(p/(1−p)) 对 x 的线性模型，系数是「对数几率」的变化；概率边际效应随 x 变化。",
    ),
    _c(
        id="ld-m4", concept="ldv", dimension="mathematical", kind="numeric", difficulty=2,
        stem="某 Logit 系数为 0.7。对应的优势比（odds ratio）约为多少？",
        answer="2.01", tolerance=0.02,
        explanation="优势比 = exp(0.7) ≈ 2.01，表示 x 增加 1 单位时几率约变为原来的 2 倍。",
    ),
    _c(
        id="ld-a4", concept="ldv", dimension="application", kind="choice", difficulty=2,
        stem="二值因变量直接用 OLS 的主要问题是？",
        options=(
            "A. 系数一定有偏且无法解释",
            "B. 预测值可能越界，且异方差必然存在",
            "C. 样本量会自动减少",
            "D. 不能加入控制变量",
        ),
        answer="B",
        explanation="线性概率模型可以估，但预测概率可能小于 0 或大于 1，误差方差也随 x 变化；推断要用稳健标准误。",
    ),
    _c(
        id="ld-j4", concept="ldv", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「Logit 的系数可以直接读作边际效应。」请评价。",
        rubric=(
            RubricPoint("Logit 是非线性的，边际效应随 x 变化", ("非线性", "随", "变化")),
            RubricPoint("应报告平均边际效应或在特定点的边际效应", ("平均边际", "特定点", "边际效应")),
            RubricPoint("系数尺度是对数几率，不是概率", ("对数几率", "概率", "尺度")),
        ),
        explanation="Logit 系数是 log-odds 尺度；要谈「概率变化多少」，必须换算成边际效应并说明在哪个点。",
        misconception="level_regression",
    ),
    _c(
        id="ps-c4", concept="psm", dimension="conceptual", kind="choice", difficulty=2,
        stem="倾向得分（propensity score）指的是？",
        options=(
            "A. 给定协变量下的处理概率",
            "B. 处理效应本身",
            "C. 因变量的预测值",
            "D. 匹配误差",
        ),
        answer="A",
        explanation="倾向得分是 P(处理 | 协变量)，把多维协变量压缩成一维概率，用于匹配或加权。",
    ),
    _c(
        id="ps-m4", concept="psm", dimension="mathematical", kind="choice", difficulty=2,
        stem="PSM 的平衡性检验主要看什么？",
        options=(
            "A. 匹配后协变量在处理组与对照组之间是否平衡",
            "B. 模型 R² 是否高",
            "C. 处理效应是否显著",
            "D. 样本量是否足够大",
        ),
        answer="A",
        explanation="匹配的目的是让两组在协变量上可比；标准化差异、方差比等平衡指标比 R² 更能说明匹配质量。",
    ),
    _c(
        id="ps-a4", concept="psm", dimension="application", kind="choice", difficulty=3,
        stem="做了倾向得分匹配后，估计仍可能有偏。主要原因是？",
        options=(
            "A. 未观测混杂仍然存在",
            "B. 样本量太大",
            "C. 协变量太少",
            "D. 标准误太小",
        ),
        answer="A",
        explanation="PSM 只能平衡可观测协变量；如果存在未观测混杂，匹配后的差异仍不是因果效应。",
    ),
    _c(
        id="ps-j4", concept="psm", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「做了倾向得分匹配，就相当于随机实验。」请评价。",
        rubric=(
            RubricPoint("PSM 只能平衡可观测协变量", ("可观测", "协变量", "未观测")),
            RubricPoint("需要共同支撑与匹配质量检验", ("共同支撑", "匹配", "平衡")),
            RubricPoint("未观测混杂仍在，不能等同于随机化", ("未观测", "随机", "混杂")),
        ),
        explanation="PSM 让「可观测条件下」的两组可比，不是随机分配；隐藏偏误无法靠匹配消除。",
        misconception="correlation_causal",
    ),
    _c(
        id="ml-c4", concept="mle", dimension="conceptual", kind="choice", difficulty=2,
        stem="在正则条件下，极大似然估计（MLE）的大样本性质是？",
        options=(
            "A. 有偏但方差最小",
            "B. 一致、渐近正态、渐近有效",
            "C. 一定无偏",
            "D. 不需要分布假设",
        ),
        answer="B",
        explanation="MLE 在正则条件下一致、渐近正态，并在渐近意义下达到 Cramér-Rao 下界；有限样本可能有偏。",
    ),
    _c(
        id="ml-m4", concept="mle", dimension="mathematical", kind="numeric", difficulty=3,
        stem="似然比统计量 LR = 6，自由度 df = 2。5% 临界值约为 5.99，p 值大约是多少？",
        answer="0.05", tolerance=0.005,
        explanation="LR 刚好超过 5% 临界值，p 值约为 0.05。",
    ),
    _c(
        id="ml-a4", concept="mle", dimension="application", kind="choice", difficulty=3,
        stem="Wald 与 LR 统计量在同一模型上差异很大。最应该检查什么？",
        options=(
            "A. 模型设定、小样本性质与非线性程度",
            "B. 样本量是否太大",
            "C. 因变量的单位",
            "D. 直接忽略差异",
        ),
        answer="A",
        explanation="三种检验渐近等价，但小样本或强非线性下可能差异明显；应检查设定、样本量与参数化方式。",
    ),
    _c(
        id="ml-j4", concept="mle", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「MLE 一定比 OLS 好，因为它是极大似然。」请评价。",
        rubric=(
            RubricPoint("MLE 依赖分布假设，误设时可能不一致", ("分布", "假设", "误设")),
            RubricPoint("OLS 在 Gauss-Markov 下已是 BLUE", ("Gauss", "BLUE", "OLS")),
            RubricPoint("选择要看模型目的与稳健性，不是名字", ("目的", "稳健", "选择")),
        ),
        explanation="MLE 的有效性建立在正确分布假设上；假设错了，OLS 或稳健方法可能更可靠。",
    ),
    # ---------------------------------------------------------------- 补库：时间序列
    _c(
        id="pc-c4", concept="pca", dimension="conceptual", kind="choice", difficulty=2,
        stem="主成分之间的统计关系是？",
        options=(
            "A. 高度正相关",
            "B. 正交（不相关）",
            "C. 一定同方差",
            "D. 一定服从正态分布",
        ),
        answer="B",
        explanation="主成分是协方差矩阵的特征向量，彼此正交；第一主成分解释最大方差，之后依次递减。",
    ),
    _c(
        id="pc-m4", concept="pca", dimension="mathematical", kind="numeric", difficulty=2,
        stem="第一主成分解释 60% 的方差，第二主成分解释 25%。前两个主成分的累计解释率是多少？",
        answer="0.85", tolerance=0.005,
        explanation="累计解释率 = 60% + 25% = 85%。",
    ),
    _c(
        id="pc-a4", concept="pca", dimension="application", kind="choice", difficulty=3,
        stem="先用主成分降维，再把主成分放进回归。标准误要特别注意什么？",
        options=(
            "A. 主成分是生成回归量，存在两步估计的不确定性",
            "B. 标准误一定更小",
            "C. 不需要标准误",
            "D. 只能用普通 OLS 标准误",
        ),
        answer="A",
        explanation="主成分由样本估计得到，第二阶段把估计误差带进回归；严格推断要考虑生成回归量问题，或至少说明这一限制。",
    ),
    _c(
        id="pc-j4", concept="pca", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「第一主成分一定有一个清晰的经济含义。」请评价。",
        rubric=(
            RubricPoint("主成分是原始变量的线性组合，未必可解释", ("线性组合", "未必", "解释")),
            RubricPoint("需要看载荷、旋转或与理论的对应", ("载荷", "旋转", "理论")),
            RubricPoint("不能把统计降维结果直接当因果机制", ("因果", "机制", "统计")),
        ),
        explanation="主成分只追求方差最大，不保证可解释；经济含义要靠载荷和理论去论证。",
    ),
    _c(
        id="ar-c4", concept="ar", dimension="conceptual", kind="choice", difficulty=2,
        stem="AR(1) 过程 y_t = φ y_{t−1} + ε_t 平稳的条件是？",
        options=(
            "A. |φ| < 1",
            "B. φ > 1",
            "C. φ = 1",
            "D. φ 可以取任意值",
        ),
        answer="A",
        explanation="|φ| < 1 时冲击逐渐衰减，过程平稳；φ = 1 是单位根，|φ| > 1 爆炸。",
    ),
    _c(
        id="ar-m4", concept="ar", dimension="mathematical", kind="numeric", difficulty=3,
        stem="AR(1) 的系数 φ = 0.8。冲击的半衰期约为多少期？",
        answer="3.1", tolerance=0.1,
        explanation="半衰期 = ln(0.5)/ln(0.8) ≈ 3.1 期；φ 越接近 1，冲击越持久。",
    ),
    _c(
        id="ar-a4", concept="ar", dimension="application", kind="choice", difficulty=2,
        stem="回归残差存在明显自相关。最合适的处理是？",
        options=(
            "A. 加入滞后项，或用 Newey-West 等稳健标准误",
            "B. 删掉一部分样本",
            "C. 改用固定效应",
            "D. 提高 R²",
        ),
        answer="A",
        explanation="若自相关来自动态结构，加滞后项；若只是推断问题，用 HAC/Newey-West 标准误。两者目的不同。",
    ),
    _c(
        id="ar-j4", concept="ar", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「AR 模型的 R² 很高，说明预测一定好。」请评价。",
        rubric=(
            RubricPoint("样本内 R² 高可能是过拟合或趋势所致", ("样本内", "过拟合", "趋势")),
            RubricPoint("要看残差诊断与参数稳定性", ("残差", "诊断", "稳定")),
            RubricPoint("预测好坏要用样本外误差衡量", ("样本外", "预测误差")),
        ),
        explanation="时间序列的 R² 很容易被趋势和滞后项抬高；预测能力必须用样本外表现检验。",
        misconception="r2_goodness",
    ),
    _c(
        id="va-c4", concept="var", dimension="conceptual", kind="choice", difficulty=2,
        stem="VAR 模型的每个方程包含什么？",
        options=(
            "A. 只有自身变量的滞后",
            "B. 所有变量的滞后",
            "C. 只有同期变量",
            "D. 只有固定效应",
        ),
        answer="B",
        explanation="VAR 把每个变量都对所有变量的滞后项回归，用来刻画系统内的动态互动。",
    ),
    _c(
        id="va-m4", concept="var", dimension="mathematical", kind="numeric", difficulty=2,
        stem="VAR(2) 含 3 个变量，每个方程有多少个系数（含截距）？",
        answer="7", tolerance=0.001,
        explanation="每个方程有 3 个变量 × 2 阶滞后 = 6 个斜率系数，再加 1 个截距，共 7 个。",
    ),
    _c(
        id="va-a4", concept="var", dimension="application", kind="choice", difficulty=3,
        stem="VAR 模型的滞后阶数应该怎么选？",
        options=(
            "A. 看 AIC/BIC，并检查残差诊断",
            "B. 越大越好",
            "C. 固定为 1 阶",
            "D. 只看 R²",
        ),
        answer="A",
        explanation="滞后阶数要在拟合与参数数量之间权衡；信息准则配合残差白噪声检验，比「越大越好」可靠。",
    ),
    _c(
        id="va-j4", concept="var", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「VAR 里某个系数显著，就说明这个变量导致了另一个变量。」请评价。",
        rubric=(
            RubricPoint("Granger 因果只是预测性，不是结构因果", ("Granger", "预测", "不是因果")),
            RubricPoint("需要识别假设或外部信息才能谈结构冲击", ("识别", "结构", "冲击")),
            RubricPoint("遗漏变量与同期相关仍会干扰", ("遗漏", "同期", "相关")),
        ),
        explanation="VAR 系数显著只说明历史信息有预测力；结构解释要靠识别，比如短期/长期约束。",
        misconception="correlation_causal",
    ),
    _c(
        id="ga-c4", concept="garch", dimension="conceptual", kind="choice", difficulty=2,
        stem="GARCH 模型主要刻画的是？",
        options=(
            "A. 条件均值",
            "B. 条件方差/波动率",
            "C. 个体固定效应",
            "D. 工具变量",
        ),
        answer="B",
        explanation="GARCH 让方差随时间变化并依赖过去的冲击与方差；均值方程通常是另一部分。",
    ),
    _c(
        id="ga-m4", concept="garch", dimension="mathematical", kind="numeric", difficulty=3,
        stem="ARCH(1) 模型 σ²_t = ω + α ε²_{t−1}，ω = 0.0001，α = 0.5。无条件方差是多少？",
        answer="0.0002", tolerance=0.00001,
        explanation="无条件方差 = ω/(1−α) = 0.0001/0.5 = 0.0002。",
    ),
    _c(
        id="ga-a4", concept="garch", dimension="application", kind="choice", difficulty=2,
        stem="收益率序列出现明显的波动率聚集。最合适的模型是？",
        options=(
            "A. GARCH 类模型",
            "B. 固定效应模型",
            "C. 工具变量",
            "D. 直接删掉极端值",
        ),
        answer="A",
        explanation="波动率聚集意味着条件方差有记忆；GARCH 正是为这种动态波动建模的。",
    ),
    _c(
        id="ga-j4", concept="garch", dimension="judgment", kind="short", difficulty=3,
        stem="有同学说：「GARCH 参数不显著，就说明没有波动率聚集。」请评价。",
        rubric=(
            RubricPoint("不显著可能来自样本短、模型设定或参数化", ("样本", "设定", "参数")),
            RubricPoint("应先看残差平方的自相关等诊断", ("残差", "平方", "自相关")),
            RubricPoint("不对称或结构变化可能需要 GJR/EGARCH 等扩展", ("不对称", "GJR", "EGARCH", "结构")),
        ),
        explanation="参数不显著只是「这个 GARCH 设定没抓住」，不等于波动率没有记忆；诊断和扩展模型都要看。",
    ),
]

_BY_ID = {p.id: p for p in PROBLEMS}


def get(problem_id: str) -> Problem | None:
    return _BY_ID.get(problem_id)


def by_concept(concept: str) -> list[Problem]:
    return [p for p in PROBLEMS if p.concept == concept]


def pick(
    concept: str,
    dimension: str | None = None,
    exclude: set[str] | None = None,
    max_difficulty: int | None = None,
) -> Problem | None:
    """挑一道题：优先指定维度、按难度上限收窄，避开刚做过的题。

    max_difficulty 用来在答错后降一档；这个难度档没有题就退回整池，不硬凑。
    """
    pool = by_concept(concept)
    if dimension:
        narrowed = [p for p in pool if p.dimension == dimension]
        if narrowed:
            pool = narrowed
    if max_difficulty is not None:
        easier = [p for p in pool if p.difficulty <= max_difficulty]
        if easier:
            pool = easier
    if exclude:
        # 全部做过了就返回 None，让调用方决定是换维度还是进入复习，
        # 而不是在这里悄悄把做过的题再发一遍
        pool = [p for p in pool if p.id not in exclude]
    return pool[0] if pool else None


def coverage() -> dict:
    """题库覆盖情况：哪个知识点、哪个维度有几道题。"""
    out: dict[str, dict[str, int]] = {}
    for p in PROBLEMS:
        out.setdefault(p.concept, {d: 0 for d in DIMENSIONS})
        out[p.concept][p.dimension] += 1
    return out


def stats() -> dict:
    return {
        "total": len(PROBLEMS),
        "concepts": len({p.concept for p in PROBLEMS}),
        "by_dimension": {d: sum(1 for p in PROBLEMS if p.dimension == d) for d in DIMENSIONS},
        "by_kind": {k: sum(1 for p in PROBLEMS if p.kind == k) for k in ("choice", "numeric", "short")},
    }
