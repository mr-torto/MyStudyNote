# CodeGraph 方案调研：从代码关系图到 AI 辅助理解

## 执行摘要

CodeGraph 不是一个边界统一的技术名词。它既可能泛指 AST、调用图、依赖图和代码知识图谱，也可能指某个同名开源项目。更严格的 Code Property Graph（CPG）则是一类将语法、控制流和程序依赖统一到属性图中的程序表示。调研和选型时，必须先确认方案实际包含哪些节点、边和分析能力，不能仅凭“CodeGraph”这个名字推断它拥有完整调用图、数据流或污点分析能力。

CodeGraph 最适合解决文本检索和单点符号导航不擅长的多跳结构问题，例如调用链、变更影响面、相关测试选择以及 Agent 上下文裁剪。它不应取代文本搜索、LSP、编译器、向量检索、构建系统和测试系统。比较稳妥的工程组合是：文本搜索负责发现，LSP 或编译索引负责精确绑定，CodeGraph 负责关系扩展，向量检索负责自然语言召回，编译和测试负责最终验证。

对于 Android 或 AOSP，大规模落地的难点不在图数据库，而在语义来源。只解析 Java、Kotlin、C++ 的语法树，无法自动跨越 Soong、AIDL/Binder、JNI、Manifest、资源、SELinux、`init.rc` 和生成代码。建议先从符号、定义引用、构建模块、调用关系和相关测试做最小方案，再按真实场景逐步补充 Android 特有关系。

## 为什么代码搜索还不够

在小型仓库中，`rg` 配合 IDE 跳转通常足够高效。但仓库增长到数百万行代码、包含多个语言和构建系统后，很多问题不再是“某个字符串在哪里”，而是“一个入口经过哪些模块到达实现”“修改这个接口会影响哪些调用者和测试”“某个输入是否可能到达危险 API”。

纯文本搜索擅长错误码、日志、配置和精确标识符，但无法区分同名符号，也不会自动拼接多跳关系。LSP 擅长定义、引用、实现和类型关系，但主要服务编辑态的语言语义，不天然承担跨语言、跨仓库、历史版本和工程元数据的统一图谱。向量检索擅长从自然语言找到语义相似代码，却难以证明两个函数存在真实调用或依赖关系。

CodeGraph 的价值是把这些关系提前结构化，让一次查询可以沿着 `调用者 → 被调用者 → 实现类 → 构建模块 → 相关测试` 逐层扩展，并且把每个结论追溯到源码位置。

下面这张图说明四类能力的分工。它们是互补关系，不是替代关系。

```mermaid
flowchart LR
    Q[开发者或 Agent 问题] --> R{问题类型}
    R -->|错误码/日志/配置| T[文本搜索\nrg / BM25]
    R -->|定义/引用/类型| L[LSP / 编译索引]
    R -->|自然语言功能描述| V[向量检索]
    R -->|调用链/影响面/依赖| G[CodeGraph]
    T --> S[候选符号或文件]
    L --> S
    V --> S
    S --> G
    G --> C[受预算约束的证据子图]
    C --> A[回答、修改计划或测试建议]
    A --> B[编译与测试验证]
```

## 先把几个容易混淆的概念分开

代码图是上位概念。只要将代码实体或程序分析结果表示为节点和边，就可以称为 code graph。AST、控制流图、调用图、依赖图、符号引用图和 CPG 都属于代码图的不同形式。

AST（抽象语法树）表示代码的语法层次，回答“这段代码由哪些语法结构组成”。CFG（控制流图）描述分支、循环、跳转和异常条件下的可能执行顺序。DFG（数据流图）或数据依赖图描述值从定义到使用的传播。调用图连接调用点和可能的目标方法。符号图则表示声明、定义、引用、继承和实现。

CPG 的边界更明确。2014 年的经典论文将语法、控制流和程序依赖统一到属性图中，使查询能够跨越多种程序视图。Joern 是其代表性实现。当前 Joern CPG 除 AST、CFG 和程序依赖外，还覆盖调用、类型、绑定、继承、命名空间和 overlay 等结构。

代码知识图谱比 CPG 更宽泛。它可能只有文件、类型、函数、调用和依赖，也可能继续融合文档、Issue、提交、代码所有者、运行时 trace、测试和业务概念。代码知识图谱没有统一 schema，所以“使用知识图谱”不能证明方案包含 CFG 或数据流。

判断一个方案时，可以使用下面这张分类图。

```mermaid
flowchart TD
    A[某个 CodeGraph 方案] --> B{包含哪些关系}
    B -->|文件、目录、import| C[依赖图/模块图]
    B -->|定义、引用、实现| D[符号图/代码导航索引]
    B -->|调用点到候选方法| E[调用图]
    B -->|AST + CFG + 程序依赖| F[CPG 类程序表示]
    B -->|代码 + 文档 + Issue + 提交| G[代码知识图谱]
    C --> H[检查来源、精度与版本]
    D --> H
    E --> H
    F --> H
    G --> H
```

同名项目也需要区分。例如 `colbymchenry/codegraph` 和 `codegraph-ai/CodeGraph` 是不同仓库，能力和实现不能互相套用。文章或方案中应同时写明 owner、仓库 URL 和版本。

## CodeGraph 的整体架构

一个可服务 IDE、CI 和 Coding Agent 的 CodeGraph，不应只是“解析 AST 后写入 Neo4j”。更合理的架构是一条分层精度的索引管线：Tree-sitter 提供快速且容错的语法结构；LSP、SCIP、编译器前端和类型检查器补充精确语义；构建系统提供模块、依赖、生成代码和编译参数；静态分析层按需生成控制流、数据流和污点关系；归一层将不同分析器对同一符号的描述合并；存储层分别承担文本查找、符号导航、图遍历和版本管理。

```mermaid
flowchart LR
    A[Git 仓库 / 工作区] --> B[版本与权限快照]
    B --> C[语言、目录、模块发现]
    C --> D1[Tree-sitter\n快速语法解析]
    C --> D2[LSP / SCIP\n定义与引用]
    C --> D3[编译器前端\n类型与绑定]
    C --> D4[构建系统\n目标、依赖、生成代码]
    D1 --> E[实体归一与冲突处理]
    D2 --> E
    D3 --> E
    D4 --> E
    E --> F1[基础图\n文件、符号、AST]
    E --> F2[语义图\n类型、继承、调用]
    F1 --> G[Overlay 分析层]
    F2 --> G
    G --> G1[CFG / 局部数据流]
    G --> G2[跨过程摘要 / 污点流]
    G --> G3[测试、提交、所有权、运行时]
    G1 --> H[混合存储层]
    G2 --> H
    G3 --> H
    H --> I1[文本与符号索引]
    H --> I2[图邻接索引]
    H --> I3[快照与权限元数据]
    H --> I4[向量索引]
    I1 --> J[查询服务 / MCP]
    I2 --> J
    I3 --> J
    I4 --> J
    J --> K1[IDE]
    J --> K2[CI / PR Bot]
    J --> K3[Coding Agent]
```

这里最关键的不是箭头数量，而是每条事实都要记录来源。例如同一条调用边可能来自编译器绑定、LSP、Tree-sitter 启发式或运行时 trace。它们的可信度不同，不能静默覆盖，也不能在查询结果中等价展示。

建议每条边至少携带 `analyzer`、`analyzer_version`、`confidence`、`evidence_location`、`build_configuration` 和 `snapshot_id`。调用关系还应区分 `exact`、`possible`、`syntactic`、`runtime-observed` 和 `framework-inferred`。

## 不同解析能力应该如何分工

Tree-sitter 适合快速、多语言和容错解析。代码尚未编译、文件存在语法错误或编辑器每次按键后，它仍能产出具体语法树。它适合抽取文件、类、函数、参数、import 和调用表达式等结构，也适合作为长尾语言的降级方案。

它的边界同样明确。仅看到 `foo.bar()`，无法可靠判断 `bar` 最终绑定到哪个重载方法，也无法自动获得跨文件类型推断、宏展开、泛型实例化和动态分派结果。通过语法猜出的调用边应标记为候选或启发式，而不是精确事实。

编译器前端和类型检查器负责名称绑定、类型推断、重载决议、继承实现、泛型模板和条件编译等真实语义。工程上不适合自研所有语言的类型系统，应优先复用 Clang、Javac、Kotlin compiler、Roslyn、TypeScript compiler、`go/types`、rust-analyzer 或 Pyright 等能力。

LSP 适合在线语义查询和未提交代码。它可以提供定义、引用、实现、调用层级、类型层级和诊断，但协议能力由语言服务器协商，结果也依赖当前项目是否正确加载。LSP 不是天然的全仓离线索引格式，也不是 commit 级不可变快照。

SCIP 适合把多语言索引器的定义、引用和符号关系转换为可持久化的统一格式。它适合作为符号语义摄取层，但不应被当成完整 CPG。完整 AST、CFG、数据流、构建目标和权限信息仍需要独立来源。

## 图模型应该先做什么

CodeGraph 的 schema 可以按成本逐层扩展。第一层是仓库、提交、文件、目录、模块和构建目标；第二层是类、函数、方法、变量、调用点和语法包含关系；第三层是符号、类型、定义、引用、继承、实现和重载绑定；第四层是调用、控制流和数据流；第五层才是测试、提交历史、所有权、运行时 trace、文档和业务实体。

最小方案没有必要把每个表达式都作为在线节点，也不需要一开始就做全程序污点分析。高频查询通常集中在符号、定义引用、调用者、被调用者、实现类、构建模块和相关测试。完整 AST 可以压缩保存并按需展开，局部数据流可以预计算，跨过程数据流则通过函数摘要和限定 source/sink 的查询按需执行。

推荐的核心实体关系如下：

```mermaid
classDiagram
    class Repository
    class Commit
    class File
    class BuildTarget
    class Symbol
    class SymbolVersion
    class Occurrence
    class Type
    class CallSite
    class Test

    Repository "1" --> "many" Commit : 包含快照
    Commit "1" --> "many" File : 固定版本
    File "many" --> "many" BuildTarget : 属于
    Symbol "1" --> "many" SymbolVersion : 不同提交版本
    SymbolVersion "1" --> "many" Occurrence : 定义或引用
    SymbolVersion "many" --> "many" Type : 类型/继承/实现
    CallSite "many" --> "many" SymbolVersion : 精确或候选调用
    Test "many" --> "many" SymbolVersion : 验证或覆盖
```

源码位置不适合作为永久符号身份，插入一行代码就会让位置变化。实体 ID 应优先采用 SCIP 全限定符号、编译器 USR、JVM 签名或 Roslyn SymbolKey 等稳定标识，再退化为包名、全限定名和规范化签名。文件范围应作为 occurrence 属性保存。

## 增量索引比全量建图更重要

CodeGraph 能否用于日常开发，主要取决于提交后多久可以查到新结果，以及旧关系是否能被正确删除。增量单位不能只有文件，因为一个头文件、接口或公开签名变化，可能使调用者、实现类、翻译单元和函数摘要同时失效。

```mermaid
flowchart TD
    A[收到 commit / PR / 本地保存事件] --> B[建立不可变源码快照]
    B --> C[计算 Git diff 与文件哈希]
    C --> D[识别语言、构建目标与生成文件]
    D --> E{选择分析级别}
    E -->|快速| F[Tree-sitter 增量解析]
    E -->|语义| G[LSP / SCIP / 编译器索引]
    E -->|深度| H[CFG / 数据流 / 框架分析]
    F --> I[实体归一]
    G --> I
    H --> I
    I --> J[计算受影响符号和依赖闭包]
    J --> K[删除失效事实并写入新事实]
    K --> L[更新正向/反向邻接与搜索索引]
    L --> M[校验完整性]
    M --> N[原子发布 snapshot_id]
    N --> O[IDE / CI / Agent 查询]
```

可以分别维护文件内容哈希、语法哈希、公开 API 哈希、构建输入哈希、类型环境哈希和函数摘要哈希。文件内容改变但公开 API 不变时，只重算局部结构；导出签名发生变化时，再扩散到直接依赖模块；函数摘要变化时，增量传播到相关调用者。

分支也不适合复制整张主干图。更经济的模型是“主干基线 + 分支差异覆盖层”：分支只保存新增或修改节点、边和删除标记，查询先读覆盖层再回退到主干。索引构建完成后应通过 `snapshot_id` 原子切换，避免一次查询混入两个提交的关系。

## 存储层不应只选一个图数据库

代码搜索、符号导航、图遍历和向量召回是不同负载。把全部数据塞进一个通用图数据库，原型阶段很快，但全量 AST、历史提交、多租户和高频在线查询会迅速放大成本。

更稳妥的是混合存储：对象存储保存源码快照、SCIP 和中间产物；关系数据库保存仓库、租户、任务、版本和权限；倒排索引处理路径、符号和文本；专用邻接索引处理 `calls`、`called_by`、`implements` 等正反向遍历；向量索引只负责语义召回。

通用属性图数据库适合 MVP、离线探索和复杂分析，但线上查询仍应限制最大深度、最大节点数、路径数量和超节点 fan-out。对 Agent 最好暴露 `find_symbol`、`get_callers`、`find_implementations`、`impact_of_change` 和 `get_tests_for_symbol` 这类高层接口，而不是默认允许模型自由生成无约束 Cypher。

## CodeGraph 如何进入 AI Coding 工作流

Agent 面对复杂问题时，常见路径是反复搜索、读取多个文件，再手工拼接依赖关系。CodeGraph 可以将精确符号作为入口，一次返回调用者、被调用者、实现、测试和构建目标组成的证据子图，从而减少盲搜。

但图并不一定更省 token。CodexGraph 的实验表明，图方法在部分任务上提高了准确率，同时也可能增加查询轮次和输入 token；模型还可能陷入无法生成有效图查询的循环。真正有价值的不是“让 Agent 查询整张图”，而是给它一组受约束的任务工具，并对返回节点、路径深度和 token 设置硬预算。

```mermaid
sequenceDiagram
    participant U as 用户任务
    participant A as Coding Agent
    participant S as 文本/向量检索
    participant L as LSP
    participant G as CodeGraph
    participant T as 编译与测试
    U->>A: 修复问题或实施重构
    A->>S: 查找错误码、功能描述和候选文件
    S-->>A: 返回候选符号
    A->>L: 确认定义、引用和类型
    L-->>A: 返回精确符号 ID
    A->>G: 查询调用者、影响面和相关测试
    G-->>A: 返回受预算约束的证据子图
    A->>A: 生成修改计划并编辑代码
    A->>T: 编译并执行相关测试
    T-->>A: 返回验证结果
    alt 验证失败
        A->>G: 沿失败符号补充关系
    else 验证通过
        A-->>U: 返回变更与证据
    end
```

图查询结果必须包含文件、行号、提交、边来源、置信度和截断标记。没有这些信息，Agent 即使给出看似完整的调用链，也无法判断其中是否混入旧快照或启发式边。

## CodeGraph 与其他方案怎么选

| 目标 | 首选能力 | CodeGraph 的位置 | 主要风险 |
|---|---|---|---|
| 查找错误码、日志和配置 | `rg`、BM25 | 将命中结果扩展到相关符号 | 同名和注释产生噪声 |
| 跳转定义、查找引用、重命名 | LSP、编译索引 | 跨仓聚合并形成关系入口 | 项目未正确加载时语义缺失 |
| 按自然语言查找相似实现 | 向量检索与 BM25 | 沿调用、实现和测试关系扩展 | 相似不等于真实依赖 |
| 调用链和架构切片 | CodeGraph | 核心能力 | 动态调用和跨语言关系漏边 |
| 变更影响面 | Git diff + CodeGraph | 反向遍历并推荐测试 | 假阴性比假阳性更危险 |
| 大规模重构 | 图规划 + LSP 编辑 | 提供边界与影响清单 | 图本身不能保证语义等价 |
| 安全数据流 | CodeQL/专业 SAST | 展示上下文与跨模块路径 | 普通调用图不能代替污点分析 |
| 测试生成 | 图上下文 + 覆盖率 +执行反馈 | 找相关实现、依赖和既有测试 | 可编译不等于有效测试 |

需要给出一个明确判断：如果团队的主要需求只是定义跳转、引用搜索和安全重命名，应先把 LSP 和编译索引做好；如果主要问题是自然语言搜功能，应先优化 BM25 与向量检索；只有当跨文件、多模块、多语言的多跳关系已经成为瓶颈时，CodeGraph 的建设收益才会明显。

## Android 和 AOSP 场景为什么更难

AOSP 的目录结构不是最终依赖结构。Soong 根据 `Android.bp`、产品配置、架构、分区和构建变体决定真实模块关系，Kati 与 Ninja 参与后续构建。相同源码在不同 product 或 variant 下可能得到不同依赖结果，因此 CodeGraph 的快照主键不能只有 `repo + commit`，还要包含构建配置和工具链。

Android 的关键链路还会跨越多种边界：Java/Kotlin 到 AIDL Stub/Proxy，再到 Binder Service；Java native 声明到 JNI 注册表和 C++ 实现；Intent 到 Manifest 组件；资源 ID 到布局和主题；服务注册到 ServiceManager；进程启动到 `init.rc`；访问控制到 SELinux 规则。通用 AST 或调用图不会自动建立这些关系。

```mermaid
flowchart LR
    A[App / Framework Java-Kotlin] -->|方法调用| B[AIDL Interface]
    B -->|生成代码| C[Proxy / Stub]
    C -->|Binder transaction| D[System Service]
    D -->|JNI 声明与注册| E[Native C++]
    E -->|HAL 接口| F[HAL / Driver]
    G[Android.bp / Soong] -.构建目标与依赖.-> A
    G -.生成代码.-> C
    G -.链接关系.-> E
    H[Manifest / Intent] -.组件入口.-> A
    I[SELinux / init.rc] -.权限与进程启动.-> D
    J[Perfetto / coverage] -.运行时已观察关系.-> D
    J -.运行时已观察关系.-> E
```

因此，面向 Android 的图谱至少要加入 Soong module、build target、APEX、partition、AIDL/HIDL interface、Binder transaction、JNI binding、Android component、resource、permission、SELinux domain、init service 和 test target。每条边还应记录 product、variant、架构、提交和来源。

适合 Android 团队的切入点不是一次索引整个 AOSP，而是先选一个相对独立的域，例如 SystemUI、Media、Bluetooth 或某个 vendor HAL。先验证定义引用、模块依赖、直接调用和相关测试能否带来收益，再补充 Binder/JNI 等领域关系。

## 最小可行方案

一个 4～8 周的 MVP 可以只支持团队最常用的 2～3 种语言，采用 Tree-sitter 加少量 SCIP/编译器索引器，建立仓库、提交、文件、模块、类、方法、符号、类型和 occurrence 节点，支持 `contains`、`defines`、`references`、`imports`、`calls`、`extends`、`implements` 和 `test-of` 等关系。

存储可先使用 PostgreSQL 节点边表和双向索引，对象存储保存原始索引文件；如果已有搜索服务，再接入符号和文本索引。API 先提供符号搜索、定义引用、调用者、被调用者、实现类、三跳以内遍历、影响面和相关测试，不必立即引入大型图数据库集群。

```mermaid
flowchart LR
    A[Git commit] --> B[Tree-sitter]
    A --> C[SCIP / 编译器索引]
    B --> D[统一 Symbol / Occurrence / Call Schema]
    C --> D
    D --> E[(PostgreSQL 节点边表)]
    D --> F[(对象存储中的原始索引)]
    E --> G[REST / MCP 高层查询]
    G --> H1[IDE 调用关系]
    G --> H2[PR 影响面]
    G --> H3[Agent 上下文]
```

MVP 暂缓全程序污点、全量表达式 AST、跨仓历史、多租户细粒度权限和任意 Cypher。先证明高频任务能够减少文件读取和定位时间，再增加架构复杂度。

## 如何判断方案是否值得继续投入

评估 CodeGraph 不能只看“成功建图”或“查询低于 100 ms”。需要先建立真实任务集，再与 `rg`、LSP、向量检索和混合方案做 A/B 对比。

导航类指标包括 Definition Accuracy、Reference Recall@20 和调用边 Precision/Recall；影响面应优先关注 Recall，因为漏掉实际调用者比多返回几个候选更危险；Agent 指标应同时记录任务成功率、首次结果延迟、总时间、token、工具调用次数、读取文件数和人工修正时间；系统指标则包括增量索引延迟、过期边比例、P95 查询延迟、每百万行代码的 CPU、内存和磁盘成本。

可设置一组起始门槛，例如高置信语言的定义准确率达到 98%，引用召回达到 95%，影响面召回达到 95%，高置信边的过期率低于 1%，IDE 查询 P95 低于 500 ms。它们只是工程起点，必须结合仓库规模和任务难度调整。

最终应比较每个成功任务的总成本：

\[
CostPerSuccess =
\frac{模型成本 + 索引摊销 + 计算资源 + 人工复核成本}
{成功任务数}
\]

如果 CodeGraph 提高少量成功率，却显著增加 token、索引资源和维护人力，整体方案未必划算。

## 最容易踩的坑

第一个坑是把图谱的“不完整”隐藏起来。动态调用、反射、依赖注入、函数指针、生成代码和跨进程边界都可能漏掉。查询结果应表达为“已知静态路径”，并显示置信度，而不是宣称“完整调用链”。

第二个坑是错边的多跳放大。一条启发式调用边可能扩展出数百个无关节点，导致 Agent 读取更多代码。必须限制边类型、路径深度、返回节点数和超节点 fan-out，并优先保留编译器确认的关系。

第三个坑是忽略构建变体。同一提交在不同 Android product、architecture 或 feature flag 下可能形成不同图。查询必须固定到明确的 commit、build configuration 和 analyzer version。

第四个坑是把图数据库当成方案本身。图数据库只解决存储和查询，无法提供准确的类型绑定、调用关系和 Android 框架语义。真正昂贵的是分析器、构建环境恢复、增量失效、实体归一和数据质量治理。

第五个坑是让 Agent 任意写图查询。实验资料已经显示，自由图查询可能导致 token 激增、查询失败和循环。产品化接口应该是高层、可预算、可审计的工具。

第六个坑是把 CodeGraph 当成安全分析器。只有调用关系的图无法处理路径条件、净化器、别名和隐式流。安全场景应由 CodeQL 或同等级程序分析能力负责数据流求解，CodeGraph 用于组织上下文和展示证据。

## 结论

CodeGraph 的合理定位是大型代码工程中的结构化上下文路由层。它将编译器、LSP、构建系统、静态分析、Git、测试和运行时产生的关系汇集起来，为调用链、影响面、代码问答和 Coding Agent 提供可追溯的证据子图。

它的落地顺序应该从高置信、低成本的符号图开始：先解决定义、引用、调用、实现、模块和测试关系，再建设增量快照和 PR 影响面，最后才进入 Android 专项关系、跨过程数据流与企业级权限。对于 AOSP，只有把 Soong、Binder、JNI、Manifest、资源和 SELinux 等工程事实加入图谱，CodeGraph 才可能真正反映系统链路。

决定是否继续投入时，不要问“图建得有多大”，而要问它是否缩短了真实任务的定位时间、提高了影响面召回、减少了 Agent 无效读取，并且没有以不可接受的索引和维护成本换取这些收益。

## 限制

论文中的准确率和 token 数据来自特定模型、Python 仓库和基准任务，不能直接外推到 Android 或 AOSP。同名 CodeGraph 项目的性能数字主要来自项目方自述，缺少统一的独立基准。Tree-sitter、LSP、SCIP、编译器和构建系统在不同语言上的覆盖深度也不一致，正式选型前必须使用组织自己的历史任务和真实构建配置做验证。

## References

1. [Modeling and Discovering Vulnerabilities with Code Property Graphs](https://fabianyamaguchi.com/files/2014-ieeesp.pdf)
2. [Joern Code Property Graph 文档](https://docs.joern.io/code-property-graph/)
3. [Code Property Graph Specification 1.1](https://cpg.joern.io/)
4. [Joern GitHub Repository](https://github.com/joernio/joern)
5. [CodeQL：About CodeQL](https://codeql.github.com/docs/codeql-overview/about-codeql/)
6. [CodeQL：About Data Flow Analysis](https://codeql.github.com/docs/writing-codeql-queries/about-data-flow-analysis/)
7. [Tree-sitter Introduction](https://tree-sitter.github.io/tree-sitter/)
8. [Language Server Protocol Specification 3.17](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.17/specification/)
9. [SCIP Code Intelligence Protocol](https://github.com/scip-code/scip)
10. [Sourcegraph Precise Code Navigation](https://sourcegraph.com/docs/code_intelligence/explanations/precise_code_intelligence)
11. [GraphGen4Code Project](https://wala.github.io/graph4code/)
12. [CodeGraph（colbymchenry/codegraph）](https://github.com/colbymchenry/codegraph)
13. [CodeGraph（codegraph-ai/CodeGraph）](https://github.com/codegraph-ai/CodeGraph)
14. [GraphCodeAgent](https://arxiv.org/html/2504.10046v2)
15. [CodexGraph](https://arxiv.org/html/2408.03910)
16. [AOSP 构建概览](https://source.android.google.cn/docs/setup/build?hl=zh-cn)
17. [AOSP Android.bp 文件格式](https://source.android.google.cn/docs/setup/reference/androidbp?hl=zh-cn)
18. [Clang JSON Compilation Database Format Specification](https://clang.llvm.org/docs/JSONCompilationDatabase.html)
