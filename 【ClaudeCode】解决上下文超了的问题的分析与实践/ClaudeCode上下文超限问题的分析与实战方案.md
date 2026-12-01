# Claude Code 上下文快满了怎么办：从机制到工程化解决方案

## 一、先看一个常见的 Android 性能排查场景

使用 Claude Code 分析大型 Android 工程时，经常会同时涉及 Perfetto trace、CPU Profiler 数据、源码搜索、构建日志和测试结果。任务推进一段时间后，Agent 可能开始重复调查已经确认的问题，遗漏早期约束，或者在自动压缩后失去部分中间证据。

例如，排查首页列表滑动卡顿时，已经通过 trace 确认 `FeedAdapter.onBindViewHolder` 存在主线程 JSON 解析，后续任务本应转向解析线程和数据结构优化。如果主会话里又堆入大量源码、搜索结果和 Gradle 日志，Agent 可能重新把注意力转向 `RecyclerView` 缓存等次要方向。

这类现象不一定都是“窗口溢出”。提示冲突、工具错误和任务拆分不当也会导致跑偏。但当 `/context` 显示上下文占用持续升高，而且会话中保留了大量一次性工具输出时，应该把问题当作上下文管理问题处理。

本文使用 Android 应用性能排查作为示例，说明四种可落地的办法：压缩、Sub-agent 隔离、Skills 按需加载，以及跨会话交接。文中的任务和图表用于说明工作流，不代表特定 Claude Code 版本或 Android 应用的基准测试结果。

---

## 二、上下文里到底装了什么

上下文窗口不只装用户和 Agent 的对话。Claude Code 为本轮请求构造的上下文通常还包括以下内容：

- 项目指令：`CLAUDE.md`、`.claude/rules/`、已加载的 Skill 指令等。
- 会话历史：仍被保留的用户消息、Agent 回复和压缩摘要。
- 工具信息：工具定义，以及读取文件、搜索源码、执行命令后返回的结果。
- 当前任务：本轮输入及模型生成回答需要预留的空间。

![图1 Claude Code 本轮上下文的主要来源](charts/chart_context_composition.png)

图1只表示信息来源，不表示固定比例。实际占用取决于 Claude Code 版本、模型、启用的工具、任务类型和压缩时机。对于 Android 性能分析，最值得警惕的通常是大段 trace 查询结果、完整源码文件和构建日志：它们在当前步骤可能有用，但后续步骤往往只需要结论和证据位置。

Messages API 在语义上是无状态的。模型不会凭空记住上一轮，客户端需要在本轮提供仍然需要的历史，或者提供压缩后的表示。但这不等于每一轮都把此前内容逐字重新计算：Claude Code 会进行上下文管理，服务端也可能使用提示缓存。因此，“对话轮次越多就必然按平方变慢”并不是严谨结论。

更准确的判断是：输入越长，通常需要处理的 token 越多，无关信息干扰和触发压缩的概率也越高；实际延迟和费用还会受到提示缓存、模型实现、单轮工具输出大小和网络状态影响。

![图2 不同上下文管理方式下的相对变化](charts/chart_rounds_growth.png)

图2是机制示意，不是性能曲线。它表达的是：如果持续把原始工具输出留在主会话中，上下文更容易增长；压缩可以暂时释放空间；再配合 Sub-agent 隔离，可以进一步减少主会话需要保留的中间材料。

### 2.1 上下文如何量化

上下文的基本计量单位是 token，而不是字符数、文件行数或对话轮次。token 是模型分词器处理文本后的最小单元；中文、英文、代码、JSON 和日志的切分方式不同，因此“一个汉字等于一个 token”或“一个 token 等于四个字符”都只能用于粗略估算，不能作为正式统计口径。

最直接的指标是当前窗口占用率：

\[
U = \frac{C_{current}}{W_{available}} \times 100\%
\]

其中，\(C_{current}\) 是当前请求需要保留的上下文 token，\(W_{available}\) 是当前模型可用于本次会话的有效上下文容量。有效容量还要为下一次回答、工具调用和系统保留区留出空间，因此不能把模型标称窗口全部当成可自由填充的输入区。

在 Claude Code 中，先运行 `/context` 查看当前上下文占用和主要来源。它适合回答“窗口现在有多满”“哪些内容占得多”，但不等同于 API 账单，也不代表整个会话累计处理过的 token。

实际分析至少要区分下面四个指标：

| 指标 | 回答的问题 | 建议获取方式 | 不能说明什么 |
|---|---|---|---|
| 当前上下文占用 | 这一刻窗口里保留了多少内容 | `/context` | 不能直接代表累计费用 |
| 本轮输入/输出 token | 这一轮请求处理和生成了多少 token | API usage、客户端用量记录 | 不能代表窗口历史峰值 |
| 会话累计 token | 整个任务累计处理了多少输入和输出 | 对各轮 usage 求和 | 不能简单等同于唯一文本量，历史可能被重复携带 |
| 缓存 token | 稳定前缀有多少命中提示缓存 | API usage 中的缓存字段 | 命中缓存不代表内容不占上下文窗口 |

其中最容易混淆的是“当前占用”和“累计消耗”。假设当前窗口占用为 80K token，执行 `/compact` 后降到 30K，这只能说明当前会话释放了约 50K 的窗口空间；它不能抹掉此前已经处理和计费的 token。反过来，提示缓存命中可以减少稳定前缀的重复计算或费用，但这些前缀在语义上仍属于本轮上下文，仍会占用窗口容量。

如果要比较 Sub-agent 隔离是否有效，还要分别统计主会话和子会话。主会话变小不等于总 token 一定减少，因为探索内容只是转移到了子上下文。建议同时记录：

- 主会话压缩前后的 `/context` 占用与峰值。
- 每个 Sub-agent 的输入、输出和最终返回结果大小。
- 主会话与所有 Sub-agent 的累计 token 总和。
- 任务耗时、调用次数，以及压缩后丢失约束或重复调查的次数。

一次可复现的对比实验可以这样做：固定 Claude Code 版本、模型、代码提交和任务提示；方案 A 由主 Agent 完成全部搜索，方案 B 把相同搜索交给只读 Sub-agent；分别记录每个关键节点的 `/context`、各轮 usage、压缩次数和最终证据完整性。至少重复三次，再比较中位数，而不是拿单次会话下结论。

如果拿不到 API usage，只能使用 `/context` 和会话日志做近似测量。此时应明确写成“当前窗口占用对比”，不要写成“节省了多少总 token”或“费用下降了多少”。

---

## 三、先建立整体图：四层方案分别解决什么

四层方案不是互相替代，而是分别解决不同问题：

1. 压缩层：释放当前会话空间，适合继续完成眼前任务。
2. 隔离层：把大规模读取和探索留在子上下文，减少主会话污染。
3. 分层加载层：让专业指令与参考资料按需进入上下文。
4. 交接层：把任务状态落盘，让工作可以跨会话继续。

![图3 四层上下文管理策略](charts/chart_four_layers.png)

压缩是兜底，不是全部答案。真正稳定的长任务工作流，要同时控制输入规模、隔离探索过程，并把进度写到会话之外。

---

## 四、压缩：先释放当前窗口，但不要把它当记忆系统

Claude Code 会在接近上下文限制时自动压缩较早内容。用户也可以先用 `/context` 查看占用，再主动执行：

```text
/compact 保留已修改文件、测试结果、未解决问题和所有用户约束
```

带目标的压缩比只输入 `/compact` 更可靠，因为它明确告诉压缩摘要哪些内容不能丢。

压缩仍然是有损过程。只出现过一次的约束、很长的调用链和某个中间实验结果，都可能在摘要中被弱化。长期有效的信息不应该只留在早期对话中：

- 构建命令、目录边界和编码规范写入 `CLAUDE.md`。
- 模块级规则写入 `.claude/rules/`。
- 当前任务状态、证据位置和待办项写入进度文件。
- 禁止修改的文件通过权限、Hook、测试或 CI 保护，而不是只靠文字提醒。

`CLAUDE.md` 能提高约束持续可见性，但它不是强制访问控制。关键限制仍然需要确定性的工程手段兜底。

---

## 五、Sub-agent：把“大量读取、少量结论”的工作隔离出去

Sub-agent 使用独立上下文窗口和专用指令执行任务。它不会自动继承主会话的完整历史，因此主 Agent 委派时需要提供目标、范围、证据要求和输出格式。

Android 性能分析中适合委派的任务包括：

- 扫描 `app/src/`，定位所有主线程 `Gson.fromJson` 调用。
- 分析 Perfetto trace，汇总主线程超过帧预算的 slice。
- 检查 Git 历史，定位卡顿开始出现前后的可疑提交。
- 读取长构建日志，只返回首个根因错误及其依赖链。

例如，代码扫描任务可以这样写：

```text
扫描 app/src/，定位可能在主线程执行的 Gson.fromJson 调用。
只返回：文件路径、行号、所在调用链、为什么可能运行在主线程。
不要返回完整源码；无法由静态代码确认线程时，明确标为“需要运行时验证”。
最后给出不超过 5 条的优先检查列表。
```

这段提示有两个关键点：限制证据格式，同时承认静态分析无法直接证明运行时线程。Sub-agent 可以读取很多文件，但主 Agent 只需要接收结论和定位信息。

### 5.1 结论通过什么途径回到主上下文

通信链路并不是共享内存，也不是把子会话完整复制回来。主 Agent 通过 Agent 工具发起任务，Sub-agent 在独立上下文中完成搜索、工具调用和推理，最终响应再作为 Agent 工具调用结果返回主 Agent。从工具消息语义看，可以把它理解为 tool result；官方稳定承诺的核心是“结果返回主 Agent”，不必绑定某个内部序列化格式。

![图4 Sub-agent 结果回传链路](charts/chart_before_after.png)

中间的文件内容、搜索结果和工具日志通常留在子上下文，只有最终响应进入主会话。因此，返回内容必须包含主 Agent 后续决策需要的证据，例如文件路径、行号、trace slice 名称和测试结果。若只返回一句“已找到问题”，主 Agent 虽然省了上下文，却无法复核结论。

上下文隔离也不等于文件系统隔离。Sub-agent 默认可以通过获准工具访问同一项目目录；多个 Agent 并行修改同一文件可能互相覆盖。探索型 Sub-agent 最好只授予读取工具；确需并行改代码时，应使用 Git worktree 或明确划分写入目录。

### 5.2 `context: fork` 的适用边界

Claude Code 支持在 Skill 的 `SKILL.md` frontmatter 中使用 `context: fork`，让 Skill 在独立 Sub-agent 上下文中执行：

```yaml
---
name: android-codebase-search
description: 扫描 Android 工程中的调用点、定义和引用；需要读取大量源码时使用。
context: fork
agent: general-purpose
---
```

这是 Claude Code 的产品级扩展，不是现行开放 Agent Skills 核心规范中的通用字段，不能假定其他 Skills 运行时也支持。它解决的是上下文隔离，不会自动创建独立文件副本。

---

## 六、Skills：把“永久常驻”改成“按需加载”

把所有性能分析方法都塞进 `CLAUDE.md`，会让每轮任务携带大量无关指令。Skills 采用渐进式披露：先暴露用于匹配的名称和描述，触发后加载完整 `SKILL.md`，脚本和参考资料再按需读取。

描述过宽会增加误触发：

```yaml
description: 帮助优化 Android 性能
```

更具体的写法应该说明输入、目标和触发场景：

```yaml
description: >
  分析 Perfetto trace 和 CPU profile，定位 Android 主线程卡顿、掉帧与 ANR。
  当任务涉及 trace、FrameTimeline、主线程耗时或帧预算时使用。
```

Android 性能工程可以按任务边界拆成 `perfetto-trace-analysis`、`android-build-verify`、`memory-leak-analysis`。主 `SKILL.md` 只保留工作流和决策标准，SQL 模板、trace 字段说明及常见模式放入 `references/`。

MCP 工具定义也会占用上下文。工具不是越多越好：分析 trace 时启用 `trace_processor` 相关能力；不需要数据库、部署或浏览器自动化时关闭对应 MCP，降低工具选择噪声。

---

## 七、长任务交接：让进度不依赖当前会话

Anthropic 在 2025 年 11 月 26 日发布的《Effective harnesses for long-running agents》中，给出了一套跨上下文窗口继续工作的思路：使用 feature list、进度日志、初始化脚本和 Git 提交保存外部状态。关键不是某个文件名，而是每次会话都能回答四个问题：当前目标是什么、已经完成什么、证据在哪里、下一步做什么。

下面是一个示意性的 `feature_list.json`。重点看可验证步骤，而不是 Android 优化方案本身：

```json
{
  "category": "performance",
  "description": "移除 FeedAdapter.onBindViewHolder 中的同步 JSON 解析",
  "steps": [
    "通过 trace 和源码定位解析调用",
    "把解析移动到数据准备阶段并缓存结果",
    "执行相关单元测试",
    "在相同场景重新采集 trace 并比较主线程耗时"
  ],
  "passes": false
}
```

`passes` 只有在验证完成后才能改为 `true`。性能优化不能只以“代码已修改”为完成标准，至少要保留修改前后使用同一设备、同一构建类型、同一操作路径的验证结果。

进度文件只记录交接需要的信息：

```text
Feature: FeedAdapter 移除主线程 JSON 解析
Status: BLOCKED
Evidence: traces/feed_before.perfetto-trace，FeedAdapter.kt:118
Verified: 代码路径已确认；尚未完成修改后 trace 对比
Next: 将解析移到 Repository 数据准备阶段，补单元测试后重新采集 trace
```

初始化脚本应快速、可失败并且失败后立即停止。下面的命令只是结构示例，模块名和测试类路径需要按项目调整：

```bash
#!/usr/bin/env bash
set -euo pipefail

./gradlew :app:assembleDebug
./gradlew :app:testDebugUnitTest --tests 'com.example.feed.FeedAdapterTest'
adb install -r app/build/outputs/apk/debug/app-debug.apk

echo "环境与基础验证已完成"
```

这种交接方式没有让模型获得永久记忆，而是把任务状态变成可读取、可验证的项目资产。新会话不必恢复全部聊天记录，只需读取任务清单、进度日志、相关 diff 和测试结果。

---

## 八、Android 性能任务如何落地这四层方案

以“首页列表滑动卡顿”为例，可以把工作流拆成下面四步：

1. 先用 `/context` 检查当前会话。如果已经积累大量无关工具输出，执行带保留目标的 `/compact`。
2. 把“源码全局扫描”“trace 查询”“Git 历史排查”交给不同的只读 Sub-agent，并要求返回统一的证据格式。
3. 主 Agent 只做证据交叉验证和方案决策；Android 性能分析步骤由 `perfetto-trace-analysis` Skill 按需加载。
4. 每完成一个可验证步骤，就更新 feature list、进度文件和 Git 状态；会话变长时主动在干净会话中继续。

治理是否有效，不要用“感觉回答更快”判断。至少记录以下指标：

- 压缩前后的 `/context` 占用情况。
- 主会话中单次工具结果的大小。
- Sub-agent 返回结果的长度与证据完整性。
- 压缩后是否仍保留文件路径、测试结果、未解决问题和用户约束。
- Android 优化前后的设备、构建类型、测试路径、trace 配置和重复次数。

只有统一测量口径，才能回答“节省了多少上下文”和“性能是否真的改善”。

---

## 九、可以直接执行的检查清单

1. 用 `/context` 看清当前占用，不凭对话轮次猜测。
2. 用带目标的 `/compact`，明确保留约束、证据、修改和待办。
3. 把长期规则写入 `CLAUDE.md`，把强制限制交给权限、Hook、测试和 CI。
4. 将“大量读取、少量结论”的任务交给只读 Sub-agent，并约束返回格式。
5. 让 Sub-agent 返回证据位置，而不只是结论。
6. 把专业工作流拆成 Skills，参考资料按需读取。
7. 关闭当前任务不需要的 MCP，减少工具定义和选择噪声。
8. 用 feature list、进度日志、Git 和测试结果完成跨会话交接。
9. 并行修改代码时使用 worktree 或明确划分文件，避免共享文件系统冲突。
10. 对上下文节省量和 Android 性能收益分别测量，不能用示意图代替实验结果。

---

## 十、结语

上下文窗口有限，复杂工程任务却会不断产生新的源码、日志、trace 和决策记录。稳定方案不是把所有信息一直留在一场对话中，而是明确区分：哪些信息要压缩，哪些探索要隔离，哪些知识要按需加载，哪些进度必须落盘。

遇到 Agent 开始重复调查或遗漏约束时，先检查 `/context`，再判断应该压缩当前会话、委派 Sub-agent，还是直接完成一次跨会话交接。把这三件事做成固定工作流，比单纯换更大的上下文窗口更可靠。

---

## References

1. [Anthropic — Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
2. [Claude Code Docs — Manage Claude's memory](https://code.claude.com/docs/en/memory)
3. [Claude Code Docs — Create custom subagents](https://code.claude.com/docs/en/sub-agents)
4. [Claude Code Docs — Extend Claude with skills](https://code.claude.com/docs/en/skills)
5. [Agent Skills Specification](https://agentskills.io/specification)
6. [Claude Platform Docs — Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
7. [Attention Is All You Need](https://arxiv.org/abs/1706.03762)
