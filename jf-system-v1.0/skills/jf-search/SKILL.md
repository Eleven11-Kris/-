# jf-search — Data Source Discovery v1.0

Helps researchers find publicly available datasets for finance, accounting, and economics research. Provides data source recommendations, access instructions, and variable mapping guidance.

---

## Trigger Keywords

**中文:** 找数据, 数据源, 有什么数据, 数据推荐, 公开数据
**English:** find data, data source, dataset, what data is available, public data

---

## Data Source Index

### U.S. Financial Data

| Database | Coverage | Access | Key Variables |
|----------|----------|--------|---------------|
| **CRSP** | U.S. stock returns, indices, mutual funds (1925-) | WRDS subscription | Daily/monthly returns, prices, shares, delisting |
| **Compustat** | U.S. public company financials (1950-) | WRDS subscription | Balance sheet, income statement, cash flow |
| **IBES** | Analyst forecasts (1976-) | WRDS subscription | EPS forecasts, recommendations, actuals |
| **TAQ** | Intraday trades and quotes | WRDS subscription | Tick-level price and volume |
| **Execucomp** | Executive compensation (1992-) | WRDS subscription | Salary, bonus, options, total compensation |
| **BoardEx** | Board composition, director networks | WRDS subscription | Board size, independence, director bios |
| **DealScan** | Syndicated loan terms | WRDS subscription | Loan amount, spread, maturity, covenants |
| **FRED** | Macroeconomic time series | **Free API** | GDP, CPI, unemployment, interest rates |
| **SEC EDGAR** | Corporate filings | **Free API** | 10-K, 10-Q, 8-K, proxy statements |
| **FF 3-Factor Data** | Fama-French factors | **Free** (Ken French website) | SMB, HML, RMW, CMA, industry portfolios |

### Chinese Financial Data

| Database | Coverage | Access | Key Variables |
|----------|----------|--------|---------------|
| **CSMAR** | Chinese stock market, financials (1990-) | Subscription (mostly university) | Returns, financial statements, governance |
| **CNRDS** | Chinese research data | Subscription | Innovation, ESG, supply chain, media |
| **Wind** | Chinese financial terminal | Subscription (terminal) | Multi-asset, macro, industry |
| **CCER** | China economic data | Subscription | Macro, industry, regional |

### International / Cross-Country

| Database | Coverage | Access | Key Variables |
|----------|----------|--------|---------------|
| **World Bank WDI** | Global development indicators | **Free API** | GDP, population, education, infrastructure |
| **IMF IFS** | International financial statistics | **Free (limited)** | Exchange rates, reserves, trade |
| **BIS Statistics** | Banking, securities, derivatives | **Free** | Cross-border lending, debt securities |
| **OECD Data** | Economic indicators for OECD | **Free API** | Productivity, trade, regulation |
| **Penn World Tables** | National accounts (1950-2019) | **Free** | PPP-adjusted GDP, capital stock, TFP |

### Survey / Household Data

| Database | Coverage | Access | Key Variables |
|----------|----------|--------|---------------|
| **Survey of Consumer Finances (SCF)** | U.S. household finances (3-year) | **Free** | Assets, debt, income, demographics |
| **Panel Study of Income Dynamics (PSID)** | U.S. longitudinal household | **Free (registration)** | Income, employment, wealth, health |
| **CFPS** | Chinese family panel | Application | Income, consumption, education, health |
| **CHFS** | Chinese household finance | Application | Assets, debt, insurance, housing |

### Specialized

| Database | Coverage | Access | Key Variables |
|----------|----------|--------|---------------|
| **Patent Data (USPTO)** | U.S. patents | **Free** | Patent grants, citations, assignees |
| **MergerMetrics** | M&A transactions | Subscription | Deal terms, advisors, targets |
| **RepRisk** | ESG risk incidents | Subscription | Environmental, social, governance incidents |
| **SASB** | Sustainability accounting | **Free (standards)** | Materiality by industry |
| **Climate Data** | Temperature, weather events | **Free (NOAA/NASA)** | Temperature, precipitation, disasters |

---

## Search Process

### Step 1: Understand the Research Design

Ask the user:
- What is your research question?
- What is your dependent variable? Key independent variable?
- What is your unit of analysis (firm, individual, country, etc.)?
- What time period and geography?
- What's your budget for data access?

### Step 2: Match Data Sources

Map the research design to available databases:
```
Research question: "How does CEO gender affect firm risk-taking?"
Unit: Firm-year
Key DV: Stock return volatility → CRSP
Key IV: CEO gender → BoardEx or hand-collected
Controls: Firm size (Compustat), Board composition (BoardEx)
```

### Step 3: Provide Actionable Recommendations

For each recommended source:
- What variables to extract
- How to access (API key, subscription, free download)
- Common pitfalls (survivorship bias, data quality issues)
- Sample merge strategy

### Step 4: Flag Limitations

- Data not publicly available → suggest proxies or alternatives
- Known quality issues → warn the user
- Expensive data → suggest free alternatives if they exist

---

## Output Format

```markdown
# Data Source Recommendations for: {Research Topic}

## Primary Data Needs

| Variable | Recommended Source | Access | Notes |
|----------|-------------------|--------|-------|
| {DV} | {database} | {access type} | {merge key, caveats} |
| {IV} | {database} | {access type} | {merge key, caveats} |

## Data Access Guide

### {Database 1}
- **Access**: {how to get it}
- **Key tables/fields**: {what to extract}
- **Merge strategy**: {how to combine with other sources}
- **Watch out for**: {common issues}

## Data Limitations
- {gap}: {suggested workaround}
```

---

## Important Constraints

1. **This skill ADVISES, does not PROVIDE data.** It tells users where to find data, not fetches it for them (except for freely available data via API).
2. **Respects paywalls.** Does not attempt to bypass paid database access.
3. **Transparent about limitations.** Clearly states when ideal data may not exist or is inaccessible.

---

## Usage

```
# Find data for a research question
jf-search: 我的研究需要中国A股上市公司的财务数据和高管特征数据

# Check if specific data exists
jf-search: Is there public data on U.S. corporate bond transactions?

# Data merge strategy
jf-search: 如何合并 CRSP 和 Compustat 数据？
```
