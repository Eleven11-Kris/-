"""课程知识节点（结构化知识图谱的初版）。

为什么不用「通用计量百科 + 向量检索」：
大模型本身就知道什么是异方差，自建百科是重复劳动且会引入检索噪声。
这里的节点只做三件事：
  1) 给语言模型一个接地锚点，避免它自由发挥；
  2) 承载分层教学所需的先修关系；
  3) 与误解分类学一一挂钩，让诊断有落点。
真正的差异化知识应该来自学生自己的课件（见 materials.py）。
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Concept:
    key: str
    name: str
    aliases: tuple[str, ...]
    prerequisites: tuple[str, ...]
    definition: str
    intuition: str
    formula: str = ""
    assumptions: tuple[str, ...] = field(default_factory=tuple)
    pitfalls: tuple[str, ...] = field(default_factory=tuple)
    related: tuple[str, ...] = field(default_factory=tuple)
    difficulty: int = 1
    # 能力边界：这个知识点在系统里能做到哪一步。
    # 写进数据而不是文档，是因为学生最容易的误解就是「知识库里有 = 系统能做」。
    runnable: str = "explain"


RUNNABLE_LABEL = {
    "direct": "系统直接算",
    "diagnose": "跑完自动诊断",
    "explain": "只能讲解",
    "unsupported": "按课程要求不做",
}


CONCEPTS: dict[str, Concept] = {
    "ols": Concept(
        key="ols",
        name="普通最小二乘（OLS）",
        aliases=("ols", "最小二乘", "普通最小二乘", "线性回归", "多元回归"),
        prerequisites=("assumptions",),
        definition="选择一组系数，使残差平方和最小；在经典假设下它是 BLUE（最优线性无偏估计）。",
        intuition=(
            "把数据点想象成散点，OLS 找的是让所有点垂直距离平方和最小的那条直线。"
            "平方是为了让正负残差都算作误差，并让解有闭式形式。"
        ),
        formula=r"\hat\beta = (X'X)^{-1}X'y",
        assumptions=(
            "模型线性于参数",
            "误差条件均值为零（外生性）",
            "同方差、无自相关",
            "解释变量无完全共线",
        ),
        pitfalls=(
            "系数是在其他变量不变时的条件相关，不等于因果效应",
            "外生性不成立时，系数有偏且不一致，样本再大也救不回来",
        ),
        related=("se", "endogeneity", "r2"),
        difficulty=1,
        runnable="direct",
    ),
    "assumptions": Concept(
        key="assumptions",
        name="经典线性回归假设",
        aliases=("假设", "经典假设", "高斯马尔可夫", "gauss-markov", "线性假设"),
        prerequisites=(),
        definition="保证 OLS 具有无偏性、一致性与有效性的那组前提条件。",
        intuition=(
            "这些假设不是形式要求，每一条都对应一个具体的失败场景："
            "外生性对应遗漏变量，同方差对应规模效应，无自相关对应时间序列。"
        ),
        pitfalls=(
            "假设不成立时，要先分清是系数有偏，还是标准误不可靠，两者的补救方式完全不同",
        ),
        related=("ols", "hetero", "autocorr", "endogeneity"),
        difficulty=1,
        runnable="diagnose",
    ),
    "se": Concept(
        key="se",
        name="标准误与 t 检验",
        aliases=("标准误", "t 检验", "t值", "置信区间", "显著性检验"),
        prerequisites=("ols",),
        definition="标准误是系数估计量的抽样标准差，衡量如果重新抽样，系数会跳动多少。",
        intuition="系数是一个随机变量。标准误描述它的抖动幅度，t 值就是系数除以抖动幅度，即信噪比。",
        formula=r"t = \hat\beta / \widehat{se}(\hat\beta)",
        pitfalls=(
            "异方差和自相关会让常规标准误严重低估真实不确定性（系数本身仍无偏）",
            "聚类标准误修正的是不确定性，不是系数",
        ),
        related=("hetero", "autocorr", "pvalue"),
        difficulty=2,
        runnable="direct",
    ),
    "pvalue": Concept(
        key="pvalue",
        name="p 值与统计显著性",
        aliases=("p值", "p 值", "显著性", "显著", "星号"),
        prerequisites=("se",),
        definition="p 值是在原假设成立的前提下，观察到当前或更极端结果的概率。",
        intuition=(
            "它回答的是：如果效应真的为零，我有多大可能看到这么大的系数。"
            "它不是效应为零的概率，也不是效应有多大。"
        ),
        pitfalls=(
            "p 值小不等于效应大：样本足够大时，微不足道的效应也会显著",
            "p 值大不等于效应为零：可能只是样本不够",
            "多重比较会系统性制造假阳性",
        ),
        related=("se", "r2"),
        difficulty=2,
        runnable="direct",
    ),
    "r2": Concept(
        key="r2",
        name="R² 与拟合优度",
        aliases=("r2", "r²", "拟合优度", "解释力", "调整r2"),
        prerequisites=("ols",),
        definition="R² 是被解释变量方差中被模型解释的比例。",
        intuition="它衡量样本内拟合得贴合不贴合，和模型对不对、系数有没有因果含义是两件不同的事。",
        formula=r"R^2 = 1 - \frac{SSR}{SST}",
        pitfalls=(
            "加变量 R² 一定上升，所以比较模型要看调整 R² 或样本外表现",
            "高 R² 可能来自共同趋势或滞后项，不代表模型有解释力",
            "低 R² 不代表系数没用，金融收益率回归的 R² 常常只有 0.01 到 0.05",
        ),
        related=("ols", "pvalue"),
        difficulty=1,
        runnable="direct",
    ),
    "hetero": Concept(
        key="hetero",
        name="异方差",
        aliases=("异方差", "同方差", "breusch-pagan", "white检验", "稳健标准误"),
        prerequisites=("ols", "se"),
        definition="误差项的方差随解释变量或观测而变化，违反同方差假设。",
        intuition=(
            "小公司和大公司的业绩波动幅度天然不同。此时 OLS 系数依然无偏，"
            "但对抖动幅度的估计错了，t 检验会虚高。"
        ),
        formula=r"LM = nR^2_{\varepsilon^2} \sim \chi^2(k)\ \text{（对残差平方做辅助回归）}",
        pitfalls=(
            "异方差不会让系数有偏，只影响标准误，这是最常见的混淆",
            "稳健标准误在样本很小时本身也不可靠",
        ),
        related=("se", "autocorr"),
        difficulty=2,
        runnable="diagnose",
    ),
    "autocorr": Concept(
        key="autocorr",
        name="自相关",
        aliases=("自相关", "序列相关", "durbin-watson", "dw", "残差相关"),
        prerequisites=("ols", "se"),
        definition="不同观测的误差项之间存在相关，常见于时间序列与面板数据。",
        intuition="今天的冲击会带到明天，信息量没有观测数看起来那么多，所以标准误被低估。",
        pitfalls=(
            "面板数据几乎必然存在组内自相关，默认就该聚类到个体",
            "DW 统计量只适合检验一阶自相关，且不适用于含滞后因变量的模型",
        ),
        related=("hetero", "panel"),
        difficulty=2,
        runnable="diagnose",
    ),
    "multicollinearity": Concept(
        key="multicollinearity",
        name="多重共线性",
        aliases=("共线性", "多重共线", "vif", "方差膨胀因子", "共线"),
        prerequisites=("ols",),
        definition="解释变量之间高度线性相关，使设计矩阵接近奇异。",
        intuition="两个变量几乎说的是同一件事，模型分不清功劳该给谁，于是系数的方差被放大，符号可能翻转。",
        formula=r"VIF_j = \frac{1}{1 - R_j^2}",
        pitfalls=(
            "共线性影响的是系数的精度，不是无偏性；删变量会引入新的遗漏变量偏误",
            "交互项、多项式项造成的伪共线性应先中心化，而不是删变量",
        ),
        related=("ols", "se"),
        difficulty=2,
        runnable="diagnose",
    ),
    "endogeneity": Concept(
        key="endogeneity",
        name="内生性",
        aliases=("内生性", "内生", "遗漏变量", "反向因果", "测量误差", "外生"),
        prerequisites=("ols", "assumptions"),
        definition="解释变量与误差项相关，导致 OLS 系数有偏且不一致。",
        intuition="三个来源：遗漏变量、反向因果、测量误差。共同后果是你估的不是你想估的那个东西。",
        pitfalls=(
            "固定效应只解决不随时间变化的遗漏变量这一种",
            "加控制变量可能引入坏控制（本身是结果或中介），反而制造偏误",
            "不能靠结果看起来合理来判断内生性是否解决",
        ),
        related=("fe", "iv", "did"),
        difficulty=3,
        runnable="diagnose",
    ),
    "fe": Concept(
        key="fe",
        name="固定效应（FE）",
        aliases=("固定效应", "fe", "个体固定效应", "双向固定效应", "组内变换", "within"),
        prerequisites=("panel", "endogeneity"),
        definition="通过组内去均值，吸收所有不随时间变化的个体特征。",
        intuition=(
            "每个公司和自己比。任何这家公司天生就有的东西（行业、文化、注册地）在做差时自动消掉，"
            "所以不需要观测到它们。"
        ),
        formula=r"y_{it} - \bar y_i = (x_{it} - \bar x_i)'\beta + (\varepsilon_{it} - \bar\varepsilon_i)",
        assumptions=(
            "严格外生性：误差与所有时期的解释变量都不相关",
            "个体效应可以是任意的，允许与解释变量相关",
        ),
        pitfalls=(
            "不随时间变化的变量会被吸收，估计不出来，这是正常行为不是报错",
            "解决不了随时间变化的内生性，比如同时影响 x 和 y 的政策冲击",
            "短面板加上持续性强的被解释变量会有 Nickell 偏误",
        ),
        related=("re", "panel", "endogeneity"),
        difficulty=3,
        runnable="direct",
    ),
    "re": Concept(
        key="re",
        name="随机效应（RE）",
        aliases=("随机效应", "re", "gls", "hausman"),
        prerequisites=("panel",),
        definition="把个体效应当作与误差项同性质的随机成分，用可行 GLS 估计。",
        intuition=(
            "如果个体差异是随机抽到的，就可以把它并入误差项，这样连不随时间变化的变量也能估。"
            "代价是必须假设它和解释变量无关。"
        ),
        assumptions=("个体效应与所有解释变量不相关（正交性）",),
        pitfalls=(
            "正交性不成立时 RE 有偏，且偏误方向不可预测",
            "Hausman 检验是判断依据，但它在小样本下功效很低",
        ),
        related=("fe", "panel"),
        difficulty=3,
        runnable="direct",
    ),
    "panel": Concept(
        key="panel",
        name="面板数据",
        aliases=("面板", "面板数据", "panel", "短面板", "平衡面板", "非平衡面板"),
        prerequisites=("ols",),
        definition="同一批个体在多个时期被重复观测的数据结构。",
        intuition=(
            "面板的好处是能自己当自己的对照，控制掉不随时间变化的混淆因素；"
            "代价是误差结构变复杂，标准误必须聚类。"
        ),
        pitfalls=(
            "先确认数据粒度：一个个体一个时期只能有一条记录，否则索引会重复",
            "不平衡面板要先判断缺失机制，退出样本可能带来选择性偏误",
            "面板不等于因果，只是多控制了一类混淆",
        ),
        related=("fe", "re"),
        difficulty=2,
        runnable="direct",
    ),
    "iv": Concept(
        key="iv",
        name="工具变量（IV / 2SLS）",
        aliases=("工具变量", "iv", "2sls", "两阶段", "过度识别", "弱工具"),
        prerequisites=("endogeneity",),
        definition="借助一个与内生解释变量相关、但与误差项无关的变量来分离外生变异。",
        intuition="找一个只通过 x 影响 y 的外生冲击，用这部分干净的变异去估系数。",
        assumptions=(
            "相关性：工具变量与内生变量相关，否则是弱工具",
            "外生性：工具变量与误差项无关，且无法直接检验",
        ),
        pitfalls=(
            "外生性不可检验，只能靠制度背景论证",
            "弱工具会让 2SLS 比 OLS 偏得更厉害",
            "工具变量多不等于好，过度识别检验通过也不证明外生",
        ),
        related=("endogeneity", "did"),
        difficulty=3,
        runnable="direct",
    ),
    "did": Concept(
        key="did",
        name="双重差分（DID）",
        aliases=("双重差分", "did", "平行趋势", "处理效应"),
        prerequisites=("panel", "endogeneity"),
        definition="比较处理组与对照组在处理前后的变化之差。",
        intuition="处理组的变化里包含时间趋势加处理效应，对照组只包含时间趋势，相减就剩下处理效应。",
        assumptions=("平行趋势：没有处理时，两组的结果变量会沿相同趋势变化",),
        pitfalls=(
            "平行趋势无法直接检验，只能看处理前趋势是否接近",
            "处理时点不一致时，传统双向固定效应估计量会有负权重问题，应改用交错 DID 的稳健估计量",
        ),
        related=("fe", "iv"),
        difficulty=3,
        runnable="direct",
    ),
    "unitroot": Concept(
        key="unitroot",
        name="单位根与协整",
        aliases=("单位根", "平稳", "平稳性", "协整", "adf", "伪回归"),
        prerequisites=("autocorr",),
        definition="单位根指序列的非平稳性来源是随机趋势；协整指多个非平稳序列存在长期均衡关系。",
        intuition="两条都随时间上涨的曲线做回归，会得到显著的系数，但那是共同趋势造出来的伪回归。",
        pitfalls=(
            "价格、指数这类水平值通常不平稳，直接回归是伪回归",
            "差分后平稳才能做常规推断；若存在协整，则应使用误差修正模型",
        ),
        related=("autocorr",),
        difficulty=3,
        runnable="explain",
    ),
    "event": Concept(
        key="event",
        name="事件研究（Event Study）",
        aliases=("事件研究", "event study", "异常收益", "超额收益", "累计异常收益", "估计窗口"),
        prerequisites=("ols", "assumptions"),
        definition="用事件前的数据估计「正常收益」模型，把事件窗口内的实际收益减去正常收益得到异常收益，再检验它是否显著异于零。",
        intuition="股价里已经包含了对事件的预期。只有超出正常波动的部分，才算事件带来的新信息。",
        formula="AR_it = R_it − (α̂_i + β̂_i·R_mt)；CAR_i = Σ AR_it",
        assumptions=(
            "估计窗口内市场模型参数稳定，不随事件改变",
            "事件窗口内没有其他混杂事件（同期公告、行业冲击、宏观消息）",
            "横截面检验要求异常收益近似独立；同一天同一行业的多家公司会破坏这一点",
        ),
        pitfalls=(
            "估计窗口与事件窗口重叠，参数被事件本身污染",
            "用事件之后的数据估参数，属于前视偏误",
            "只报 CAR 不报显著性，或只报均值不报事件日分布",
            "事件集中在一两天时，横截面 t 检验会严重高估显著性",
        ),
        related=("ols", "did", "endogeneity"),
        difficulty=3,
        runnable="direct",
    ),
    "fm": Concept(
        key="fm",
        name="Fama-MacBeth 两步回归",
        aliases=("fama-macbeth", "fama macbeth", "fm 回归", "两步回归", "横截面风险溢价"),
        prerequisites=("ols", "se"),
        definition="第一步用时间序列回归估出每个资产的因子暴露；第二步在每个时点做一次横截面回归，得到该期的因子收益；最后对各期系数取平均并检验是否为零。",
        intuition="资产定价关心「承担风险能不能换来收益」。第一步量出每个资产承担了多少风险，第二步每期给这个风险标一次价，再看平均价格是否显著不为零。",
        formula="第一步 R_it = α_i + β_i·f_t + e_it；第二步 R_it = γ_0t + γ_1t·β̂_i + u_it；γ̄ = (1/T)Σγ̂_t，SE(γ̄) = sd(γ̂_t)/√T",
        assumptions=(
            "第一步估出的暴露在样本期内稳定",
            "各期横截面回归的系数近似独立，否则标准误要修正",
            "每期横截面样本量足够大，否则单期系数噪声过大",
        ),
        pitfalls=(
            "把 T×N 个观测当独立样本算标准误，t 值会虚高好几倍",
            "忽略 β 本身是估计量带来的误差（errors-in-variables），需要 Shanken 类修正",
            "期数太少（如 30 个月）时 t 检验功效很低，不显著不等于没有溢价",
            "用全样本估 β 再回头解释每期横截面，存在前视偏误",
        ),
        related=("ols", "panel", "se"),
        difficulty=3,
        runnable="explain",
    ),
    "ldv": Concept(
        key="ldv",
        name="受限因变量（Logit / Probit / Tobit）",
        aliases=("受限因变量", "logit", "probit", "tobit", "二元选择", "离散选择", "线性概率模型"),
        prerequisites=("ols", "assumptions"),
        definition="因变量取值受限（只有 0/1，或大量 0 加一部分正值）时，用非线性模型刻画条件概率或潜变量，而不是直接套线性回归。",
        intuition="用 OLS 跑 0/1 因变量，预测值会超出 [0,1]，而且它强行假定「x 每加一单位，概率就加 β」——概率不可能一直线性地涨。",
        formula="LPM: P(y=1|x)=x'β；Logit: P=Λ(x'β)=e^{x'β}/(1+e^{x'β})；Probit: P=Φ(x'β)；Logit 边际效应 = β_k·Λ(1−Λ)",
        assumptions=(
            "潜变量模型 y* = x'β + u，观测到 y = 1(y* > 0)",
            "Logit 假定 u 服从逻辑分布，Probit 假定标准正态",
            "因变量要有足够变异；某个变量能完美区分 0 与 1 时（完全分离）系数会发散",
        ),
        pitfalls=(
            "把 logit 系数直接读成「概率变化多少」，它其实是 log odds 的变化",
            "边际效应随 x 取值变化，必须报平均边际效应（AME）或指定点的边际效应",
            "伪 R² 与 OLS 的 R² 不可比，0.2 在离散选择里已经不算低",
            "Tobit 假设「是否为正」和「正多少」是同一个决策过程；若不是，应用两部分模型",
            "面板固定效应 logit 存在附带参数问题，长 T 才可用，通常改用条件 logit",
        ),
        related=("ols", "se", "hetero"),
        difficulty=3,
        runnable="explain",
    ),
    "psm": Concept(
        key="psm",
        name="匹配与倾向得分（PSM）",
        aliases=("倾向得分", "psm", "propensity score", "匹配估计", "最近邻匹配", "双重稳健"),
        prerequisites=("endogeneity", "ols"),
        definition="用可观测特征为处理组找「相似的对照组」，用结果差异估计处理效应；倾向得分把多维特征压缩成一维概率，让匹配变得可行。",
        intuition="如果两个人所有可观测特征都一样，只有一个受了处理，那么结果差异就能归给处理——前提是没有任何不可观测的差异。",
        formula="p(X)=P(D=1|X)；ATT = E[Y(1)−Y(0)|D=1]，按 p(X) 匹配或加权后取平均",
        assumptions=(
            "条件独立（CIA）：给定可观测特征 X，处理分配与潜在结果独立",
            "共同支撑（overlap）：两组的倾向得分存在重叠区间",
            "SUTVA：一个人的处理状态不影响另一个人的结果",
        ),
        pitfalls=(
            "只能平衡可观测变量，挡不住不可观测混杂——这是它最常被夸大的地方",
            "匹配后必须做平衡性检验（标准化差异通常要求小于 0.1）",
            "卡尺与近邻个数的选择会改变结果，必须报告敏感性",
            "匹配会丢弃样本，结论只对共同支撑区域成立",
            "匹配后的标准误要考虑匹配本身的不确定性，不能直接用普通 OLS 标准误",
        ),
        related=("endogeneity", "did", "iv"),
        difficulty=3,
        runnable="explain",
    ),
    "mle": Concept(
        key="mle",
        name="极大似然与三大检验（MLE / LR / Wald / LM）",
        aliases=("极大似然", "最大似然", "mle", "似然比", "wald 检验", "拉格朗日乘数", "lm 检验"),
        prerequisites=("assumptions", "se"),
        definition="极大似然选出让「观测到这份数据」的概率最大的参数；似然比、Wald、拉格朗日乘数三种检验都从似然函数出发，大样本下渐近等价。",
        intuition="不是「让误差平方和最小」，而是「让这份数据在模型下最不意外」。三种检验只是从不同角度问同一个问题：数据支持这个约束吗？",
        formula="ℓ(θ)=log L(θ)，θ̂=argmax ℓ；LR=2(ℓ_UR−ℓ_R)；Wald=(θ̂−θ₀)'I(θ̂)⁻¹(θ̂−θ₀)；LM 用约束估计处的得分构造",
        assumptions=(
            "模型设定正确，参数位于参数空间内部",
            "正则条件成立：参数可识别、信息矩阵非奇异",
            "LR 检验要求两个模型是嵌套关系",
        ),
        pitfalls=(
            "以为 MLE 必须假设正态误差——只有在正态下 MLE 才与 OLS 完全等价",
            "小样本下三种检验可能给出不同结论，不能挑一个显著的报",
            "完全分离、边界解、参数不可识别时 MLE 不收敛",
            "对非嵌套模型用 LR 检验是错的",
        ),
        related=("ols", "se", "ldv"),
        difficulty=3,
        runnable="unsupported",
    ),
    "pca": Concept(
        key="pca",
        name="主成分分析（PCA）",
        aliases=("主成分", "pca", "principal component", "降维", "因子提取"),
        prerequisites=("multicollinearity", "ols"),
        definition="对变量做正交变换，得到一组互不相关的新变量（主成分），按方差从大到小排序，取前几个以少数维度概括大部分变异。",
        intuition="十个高度相关的财务指标，其实只在讲两三件事。PCA 找出「这几件事」，并告诉你哪件最重要。",
        formula="Σv_k = λ_k·v_k；第 k 个主成分的解释比例 = λ_k / Σλ；得分 = X·v_k",
        assumptions=(
            "变量之间存在线性结构（非线性降维要用其他方法）",
            "量纲不同时必须先标准化，否则方差大的变量会主导",
            "样本量要足够，经验上观测数至少是变量数的 5 倍",
        ),
        pitfalls=(
            "不标准化就直接做，资产规模这类大方差变量会吃掉所有主成分",
            "主成分是线性组合，通常没有直接经济含义，命名要谨慎",
            "用主成分做回归时，第二阶段的估计误差没被计入标准误",
            "主成分与因变量无关，降维可能把解释力一起丢掉",
            "用全样本算主成分再做样本外预测，属于前视偏误",
        ),
        related=("multicollinearity", "ols", "fm"),
        difficulty=2,
        runnable="explain",
    ),
    "ar": Concept(
        key="ar",
        name="时间序列模型（AR / MA / ARMA）",
        aliases=("arma", "ar模型", "ma模型", "自回归", "移动平均模型", "acf", "pacf", "白噪声"),
        prerequisites=("autocorr", "unitroot"),
        definition="用序列自身的滞后值（AR）和/或滞后扰动（MA）刻画动态；ARMA(p,q) 是两者组合，弱平稳是估计与推断的前提。",
        intuition="今天的值由昨天的值加上今天的意外决定。AR 记住的是过去的值，MA 记住的是过去的意外。",
        formula="AR(1): y_t = c + φ·y_{t−1} + e_t；MA(1): y_t = μ + e_t + θ·e_{t−1}；平稳条件 |φ| < 1",
        assumptions=(
            "弱平稳：均值、方差不随时间变化，自协方差只依赖间隔",
            "误差为白噪声，且与滞后值不相关",
            "参数在样本期内稳定",
        ),
        pitfalls=(
            "把 ACF / PACF 的截断规则记反：AR 是 PACF 截断、ACF 拖尾，MA 反过来",
            "只看 ACF/PACF 定阶，不做残差白噪声检验",
            "非平稳序列直接估 ARMA，得到的是伪结果",
            "过度差分会让 MA 部分出现单位根（不可逆），信息被过度消耗",
        ),
        related=("autocorr", "unitroot", "var"),
        difficulty=2,
        runnable="explain",
    ),
    "var": Concept(
        key="var",
        name="向量自回归（VAR）",
        aliases=("var模型", "向量自回归", "脉冲响应", "格兰杰因果", "方差分解", "svar"),
        prerequisites=("ar",),
        definition="把多个时间序列放在一起，用各自以及彼此的滞后项做回归，刻画变量之间的动态互动；配合脉冲响应与方差分解来解释。",
        intuition="单变量 AR 只问「自己影响自己」，VAR 问「谁在带动谁、带动多久」。",
        formula="Y_t = A₁Y_{t−1} + … + A_pY_{t−p} + u_t；脉冲响应 = 一次冲击 u 在后续各期的传播路径",
        assumptions=(
            "各序列平稳；非平稳时需差分或改用协整 VAR（VECM）",
            "滞后阶数足够，否则残差仍有自相关",
            "冲击正交化方式（如 Cholesky 排序）要有经济依据",
        ),
        pitfalls=(
            "直接解释 VAR 系数——它们几乎无法单独解读，必须看脉冲响应与方差分解",
            "Cholesky 排序不同，脉冲响应就不同，结论依赖排序假设",
            "「格兰杰因果」只是预测力，不是因果",
            "变量多时参数按 k²p 爆炸，自由度很快不够",
        ),
        related=("ar", "unitroot", "endogeneity"),
        difficulty=3,
        runnable="explain",
    ),
    "garch": Concept(
        key="garch",
        name="波动率模型（ARCH / GARCH）",
        aliases=("garch", "arch", "波动率聚集", "条件异方差", "波动率建模", "egarch", "tgarch"),
        prerequisites=("hetero", "ar"),
        definition="让条件方差随时间变化，用过去的冲击平方与过去的方差解释今天的方差；GARCH 用很少的参数刻画波动的持续性。",
        intuition="大波动之后往往还是大波动——这不是均值的问题，是「方差自己在聚堆」。",
        formula="GARCH(1,1): σ²_t = ω + α·e²_{t−1} + β·σ²_{t−1}；持续性 = α+β；长期方差 = ω/(1−α−β)",
        assumptions=(
            "ω > 0、α, β ≥ 0，且 α+β < 1（协方差平稳）",
            "均值方程设定正确，残差确实是白噪声",
            "冲击对波动的影响是对称的（否则需要 EGARCH / TGARCH）",
        ),
        pitfalls=(
            "把时间序列的「条件异方差」当成横截面异方差，以为用稳健标准误就解决了",
            "α+β 接近 1 说明持续性极强，冲击长期不消失，预测区间要相应放宽",
            "GARCH 只建模方差，不解释收益的方向",
            "存在杠杆效应（负冲击影响更大）时，对称 GARCH 会低估下跌后的波动",
        ),
        related=("hetero", "ar", "var"),
        difficulty=3,
        runnable="explain",
    ),
}


def get(key: str) -> Concept | None:
    return CONCEPTS.get(key)


def match_concepts(text: str, limit: int = 3) -> list[tuple[Concept, float]]:
    """按别名命中长度加权打分，长别名优先，避免泛词命中所有节点。"""
    lowered = text.lower()
    scored: list[tuple[Concept, float]] = []
    for c in CONCEPTS.values():
        best = 0.0
        for alias in c.aliases:
            a = alias.lower()
            if a and a in lowered:
                best = max(best, len(a) / 6.0)
        if best > 0:
            scored.append((c, best))
    scored.sort(key=lambda x: (-x[1], x[0].difficulty))
    return scored[:limit]


def learning_path(target: str) -> list[Concept]:
    """按先修关系给出学习顺序。"""
    seen: list[str] = []
    order: list[Concept] = []

    def visit(k: str) -> None:
        if k in seen or k not in CONCEPTS:
            return
        seen.append(k)
        for pre in CONCEPTS[k].prerequisites:
            visit(pre)
        order.append(CONCEPTS[k])

    visit(target)
    return order
