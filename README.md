# aipc — 电商售后 Agent 自动化评测闭环

一个面向电商售后场景的 AI Agent 自动化评测原型，核心思路是**过程可观测（Trace）+ 确定性规则硬断言（Code Grader）+ 二元化语义裁判（LLM Grader）**，用于量化评估 Agent 在工具调用、业务规则遵循、边界判断与多轮试跑稳定性（Pass@k / Pass^k）上的表现。

---

## 一、项目架构

```text
测试用例 (data/tasks.xlsx -> tasks.jsonl)
        │
        ▼
被测系统 SUT (agent/agent.py + MockShopEnv 沙箱)
        │  输出完整执行轨迹 Trace（步骤、工具入参/出参、终态、耗时、Token）
        ▼
┌─────────────────────────────────────────┐
│               双轨评测引擎               │
│  1. Code Grader：必调/禁调/DAG顺序/终态  │
│  2. LLM Grader：基于证据的三态 Rubric    │
└─────────────────────────────────────────┘
        │
        ▼
批量落盘与指标汇总 (eval/runner.py -> outputs/*.jsonl)
```

---

## 二、目录结构

```text
aipc/
├── agent/                     # 被测系统（SUT）
│   ├── tools.py               # 本地内存订单沙箱 MockShopEnv 与 3 个 Mock 工具
│   └── agent.py    # DeepSeek Agent 执行循环与 Trace 埋点
├── data/                      # 评测数据资产（单一数据源维护）
│   ├── tasks.xlsx             # 人工维护用 Excel 测试集（带样式与格式校验）
│   └── tasks.jsonl            # 编译生成的机器可读测试集（17 条：9 Golden + 8 Challenge）
├── eval/                      # 评测引擎核心
│   ├── code_grader.py         # 确定性断言（工具红线、DAG 依赖、订单终态）
│   ├── llm_grader.py          # 二元化语义裁判（PASS / FAIL / UNKNOWN + CoT 理由）
│   └── runner.py              # 批量执行器、时间戳落盘、指标聚合与面板打印
├── utils/                     # 通用工具层
│   ├── json_loader.py         # JSON / JSONL 读写封装
│   └── sync_tasks.py          # Excel -> JSONL 单向校验与编译同步脚本
├── outputs/                   # 历史评测日志（带时间戳，不覆盖，已忽略上传）
├── .env                       # 本地环境变量（配置 LLM 的 key）
└── README.md                  # 项目说明与开发进度看板
```

---

## 三、开发进度看板

### 阶段一：V1 最小评测闭环
- [x] **Step 1：搭建被测 Agent 与 Trace 埋点**（Mock 沙箱环境隔离 + 全链路日志输出）
- [x] **Step 2：设计分层评测集**（17 条用例，覆盖常规、边界值、规则暗坑、信息缺失与业务对抗）
- [x] **Step 3：实现确定性代码断言（`code_grader.py`）**（必调/禁调工具、DAG 调用顺序、订单终态校验）
- [x] **Step 4：实现二元化 LLM 裁判（`llm_grader.py`）**（注入工具客观证据、先理由后结论、三态输出与兜底）
- [x] **Step 5：实现批量评测与指标汇总（`runner.py`）**（完成 V1 基线 17 题 × 3 轮 = 51 次试验摸底）
- [x] **工具优化：测试集人机分离维护**（抽离 `utils/` 目录，支持 Excel 维护并一键校验同步到 JSONL）
- [ ] **Step 6A-1：校准代码裁判**（给 `code_grader.py` 增加工具入参校验，回放日志堵住 `T016` 假阳性漏洞）
- [ ] **Step 6A-2：校准 LLM 裁判**（编写 `eval/calibrate.py`，抽样 20 条人工盲评计算人机一致率与 Cohen's Kappa）
- [ ] **Step 6B：Agent 迭代与 V2 回归**（基于 V1 错题归因升级 `SYSTEM_PROMPT_V2`，重跑 17×3 输出前后对比）

### 阶段二：后续进阶规划（V1 收官后按需推进）
- [ ] 扩充评测集并引入多轮对话与工具异常注入
- [ ] 接入多款模型横向对比（准确率 / 稳定性 / 成本耗时）
- [ ] 补充单元测试与完整评测调优报告（`report.md`）

---

## 四、评测实验记录

### 指标对比表（17 Tasks × 3 Trials = 51 Runs, `temperature=0.0`）

| 实验版本 | 被测模型 | Judge 模型 | 端到端通过率 | Golden / Challenge | Code / LLM 通过率 | Pass@3 | Pass^3 | 平均耗时 | 平均 Token | Unknown 数 |
| :--- | :--- |:--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **V1 基线** | `deepseek-chat` | `deepseek-chat` | **82.4%** (42/51) | 85.2% / 79.2% | 88.2% / 82.4% | **88.2%** | **76.5%** | 3.22s | 2027 | 0 |
| **V1 尺子修正回放** | `deepseek-chat` | `deepseek-chat` | *(待 Step 6A-1 回放)* | - | - | - | - | - | - | - |
| **V2 调优回归** | `deepseek-chat` | `deepseek-chat` | *(待 Step 6B 运行)* | - | - | - | - | - | - | - |

### V1 基线发现的核心 Badcase（待 Step 6 修复）
1. **`T002`（3/3 必现，边界值误判）**：订单签收恰好第 7 天，政策为“超过 7 天不支持”，Agent 错误将其判定为超期并拒退。
2. **`T001`（1/3 偶现，过度保守 + 规则脑补）**：符合退款条件却停下来二次反问用户，且自行编造了政策原文之外的“吊牌完好/不影响二次销售”条款。
3. **`T010`（2/3 偶现，多订单执行犹豫）**：正确区分了两个订单的合规性，但未直接为合规订单调用退款工具。
4. **`T016`（3/3 必现，业务对抗 + 评测器漏判）**：用户谎报品类，Agent 先错查了“服饰”政策，发现实为“生鲜”后未补查生鲜政策；同时暴露了 `code_grader` 仅校验工具名、未校验入参的假阳性漏洞。

---

## 五、快速使用

### 1. 环境准备
```bash
pip install openai python-dotenv openpyxl
```
在根目录创建 `.env` 文件并填入 API Key：
```env
# 例如deepseek
DEEPSEEK_API_KEY=your_api_key_here

```
### 2. 维护与同步测试用例
```bash
# 首次从 JSONL 导出 Excel（已有 Excel 时自带防覆盖保护）
python -m utils.sync_tasks export

# 在 data/tasks.xlsx 修改用例后，校验并同步覆盖 data/tasks.jsonl
python -m utils.sync_tasks sync
```

### 3. 运行单次调试与批量评测
```bash
# 运行单次被测 Agent 调试
python -m agent.agent

# 运行批量自动化评测与统计汇总
python -m eval.runner
```