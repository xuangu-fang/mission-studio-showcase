# Mission Studio Showcase

Mission Studio Showcase 是 Mission Intelligence 系统面向公众的浏览器窗口。它展示任务意图如何形成已验证计划、观测如何成为证据、信念如何在不确定性下更新，以及资源受限系统为何选择行动、重访、下传、升级或弃权。

在线演示：[xuangu-fang.github.io/mission-studio-showcase](https://xuangu-fang.github.io/mission-studio-showcase/)

在真实遥感档案上选择要购买的复核，查看同一地点最终交付的合格产品与误发数。[一次复核值多少](https://xuangu-fang.github.io/mission-studio-showcase/reports/evidence-review.html)

在印尼 329 个地块的第三人评测里，可以改动实际采购费用，并给原 22 笔订单依次输入「是」「否」和「犹豫」，查看原处理规则交付什么。匿名报价、分组概率和独立结算器随页面一起发布。[打开原订单的条件决策](https://xuangu-fang.github.io/mission-studio-showcase/reports/third-review.html#capacity-panel)

仓库目前已进入 **Showcase Gate A 的多场景可运行纵切**：浏览器可以完全离线地验证并回放三组 fixed/adaptive public trace，所有任务视图都由各自同一条有序事件流驱动。

配套的私有 `mission-studio` 仓库负责 Mission Compiler、Agent Gateway、validator、planner、deterministic engine、高保真 adapter、私有 casefile 与内部部署。本公开仓库不导入任何私有源代码，只消费经过清理、带版本的 public contract 与 fixture。

## 第一个 demo 要证明什么

有价值的 Mission Intelligence demo 不是一个旋转的三维地球。访问者应该能够看到并检查下面这条闭环：

```text
任务意图 Mission Intent
  → 行动图 Action Graph
  → 观测 Observation
  → 证据 Evidence
  → 信念更新 Belief Update
  → 资源感知决策
  → 任务结果与反事实对比
```

当前任务展厅包含三组项目自有 synthetic 场景，每组都在相同初始条件下比较 fixed 与 adaptive policy：

- 自适应高光谱智能：在证据不完整与链路中断时保留稀缺证据并安排重访；
- Wildfire Rapid Response：在烟云与通信窗口变化时请求跨传感器确认；
- Maritime Search & Rescue：在燃料、误报与通信约束下收缩搜索区域。

## 当前公开体验

- Cesium 全球任务视图：离线地球贴图、可复现近极地 LEO、ground track、AOI、地面站、视锥与通信几何；
- Story Mode 的同步 Evidence Microscope：采集时扫描、观测后冻结、Evidence 框选、首次/重访对比、Belief 与链路状态；
- 面向新访问者的四步因果字幕，以及 Constraint 时刻的 Fixed / Adaptive 即时策略分叉；
- 任务意图、目标、约束和 Action Graph；
- Evidence、Belief、不确定性和“下一行动 / 原因”；
- 资源状态与统一任务时间线；
- 播放、暂停、步进、seek、事件检查与策略切换；
- 面向讲解的 Story Mode 和面向检查的 Operator Mode；
- fixed/adaptive outcome 对比；
- 三场景任务展厅与场景专属空间编码；
- 口令保护的 Serverless Gateway，用自然语言调用 DeepSeek 生成未授权的 MissionIR proposal；
- 用户明确确认后，Execution Gate 会再次验证受审 profile，并启动无外部影响的 Synthetic Sandbox adaptive run；
- 可导入 classification=public 的 `.missionrun` 科研产物，并用同一套 Public Trace validator 回放；
- Research Run 的 Uncertainty Lens 展示竞争解释、Fixed / VoI / DP Oracle 代价、主动弃权与校准边界；
- 顶栏“科研示例”可直接加载仓库内由 `mission-belief-to-evidence` 64 个 paired seeds 生成的确定性公开产物；
- 本地开发未配置 Gateway URL 时仍连接 localhost 私有 Core；
- 默认 Trace 回放继续使用静态 fixture，不依赖 Gateway。

## 本地运行

要求 Node `22.23.2` 与 pnpm `11.24.0`。

```bash
corepack pnpm install --frozen-lockfile
corepack pnpm dev
```

打开 `http://localhost:5173/mission-studio-showcase/`。

运行全部检查与 Pages 子路径构建：

```bash
corepack pnpm check
```

## 当前纵切包含

- public contract `0.1.0` 的严格 JSON Schema 验证；
- deterministic fixed/adaptive trace replay；
- adaptive HSI、wildfire response 与 maritime SAR 三组 checked fixture；
- 共享时钟上的 play、pause、step、seek、reset 与 policy switch；
- 不依赖远程地图服务的 Cesium 全球视图与 synthetic two-body ephemeris；
- mission graph、evidence/belief、constraint、resource、causal chain 和 outcome projections；
- Story / Operator 两种模式；
- 自然语言 Mission Authoring 对话框及清晰的 proposal-only authorization boundary；
- supervised confirmation、服务端 Execution Gate 与一键 Sandbox trace execution；
- unit/fixture tests 和 GitHub Pages subpath build。

## 仓库结构

```text
apps/web/                 React/Vite 浏览器应用
packages/contracts/       public schema、类型与验证器
packages/domain/          事件排序、投影、因果链与回放语义
public/fixtures/          小型、经过审查的 public trace
public/assets/            可再分发的轻量视觉资产
public/reports/           独立研究仓库产出的静态研究页面（见 S-017，勿手工编辑）
docs/                     架构、UX、计划、contract 与场景说明
tests/                    后续 interaction、a11y 与 visual tests
AGENTS.md                 coding agent 必读的边界与交接上下文
project.yaml              项目状态、Hub 关联和 contract 支持版本
```

## 推荐阅读顺序

1. [公开架构](docs/architecture/PUBLIC_ARCHITECTURE.md)
2. [Public Trace Contract](docs/contracts/PUBLIC_TRACE_CONTRACT.md)
3. [体验规范](docs/ux/EXPERIENCE_SPEC.md)
4. [实现路线图](docs/planning/IMPLEMENTATION_ROADMAP.md)
5. [开发与部署](docs/development/ENVIRONMENT_AND_DEPLOYMENT.md)
6. [首个场景](docs/scenarios/ADAPTIVE_HSI.md)
7. [多场景演示说明](docs/scenarios/MULTI_CASE_DEMO.md)

## 当前状态

`Implementing / Showcase Gate A+B / multi-case runnable demo`

静态 Story/Operator demo 不需要后端、模型 provider 或私有仓库即可运行。GitHub Pages 的自然语言 Authoring 通过受口令保护、Origin allowlist 和限频的独立 Gateway 调用 DeepSeek；本地开发仍可直连 localhost Core。DeepSeek key 永远不进入本仓库或浏览器 bundle。模型结果首先是 `proposal_only`；只有用户点击确认且服务端 Gate 复核通过后，才授权 `synthetic_sandbox_only`，不会连接真实设备或产生外部影响。

## License

License 仍需项目 owner 明确决定。在 license 加入前，公开可见不代表允许复制、修改或再分发；外部代码贡献也应等待该决策。
