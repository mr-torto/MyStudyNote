# 如何构建自己 project 专属的 harness 框架

## 一、从一个尴尬的瞬间说起

&nbsp;&nbsp;&nbsp;&nbsp;前两周，我让 Agent 帮我在 AOSP 项目里加一个 trace 插桩点。需求很清楚：在 `Choreographer` 的 `doFrame` 回调里加一个 ATrace begin/end，用于 Perfetto 抓 VSYNC-app 的耗时分布。

Agent 吭哧吭哧改了半天，最后交出来一堆代码——改倒是改了，但它把 `#include` 加在了文件末尾。AOSP 的代码风格要求 include 按模块分组排列，这么改 review 肯定过不了。退回重做，又是一轮对话。

这件事让我意识到一个问题：Agent 的能力没有问题，问题出在"它不知道这个项目的规矩"。如果每次都要在 prompt 里把 AOSP 的代码风格、编译命令、trace 插桩规范重新讲一遍，那 Agent 就不是助手，而是个需要手把手教的实习生。

&nbsp;&nbsp;&nbsp;&nbsp;答案就是一个词：**harness**。

---

## 二、什么是 harness，为什么它不是又一个 buzzword

&nbsp;&nbsp;&nbsp;&nbsp;Harness 这个词在 AI 工程圈里最早被 HumanLayer 团队系统地提出来，定义很简洁：

> coding agent = AI model(s) + harness

模型是大脑，harness 是缰绳和鞍具。没有 harness 的 agent 像一匹野马——跑得快，但方向不可控。

把 harness 放到工程语境里，它指的是围绕 agent 的一整套**配置面**：rules 文件、skills、MCP 服务器、hooks、sub-agents。这些组件共同回答了 agent 在开工前必须知道的几件事：

- 这个项目是干什么的（项目上下文）
- 代码怎么写才算对（编码规范）
- 改完代码怎么验证（构建/测试命令）
- 哪些事情绝对不能做（禁止清单）
- 遇到特定任务应该走什么流程（技能模板）

Anthropic 在 2025 年底发布的《Effective harnesses for long-running agents》里把 harness 上升到"跨 context window 的长任务可靠性方案"的高度。他们发现一个关键问题：agent 在一个 context window 里做不完复杂任务时，下一个 session 的 agent 是从零开始的——没有记忆、不知道进度、不知道代码当前状态。

他们的解法是两阶段 harness：一个 initializer agent 负责搭环境、写 feature list、建 git 仓库和进度文件；coding agent 每次只做一个 feature，做完 commit、写进度日志，保证下一个 agent 来的时候能三分钟上手。

这和真实工程团队的管理方式如出一辙——不是靠一个全知全能的工程师，而是靠一套规范的分工、交接和可验证的进度记录。

---

## 三、harness 的组件拆解：每层做什么、什么时候用

&nbsp;&nbsp;&nbsp;&nbsp;一个完整的 project harness 通常包含五层组件。按"加载频率从高到低、信息密度从粗到细"排列：

### 3.1 CLAUDE.md / Rules：Agent 的入职文档

这是每次 session 启动时自动加载的东西，相当于给新入职同事的 on-boarding doc。内容应该精炼、可执行，目标控制在 200 行以内。

必须包含的几块：

- **项目一句话描述**：这是 AOSP Android 13 的性能分析工程，主要涉及 SurfaceFlinger、Choreographer、RenderThread 的 trace 分析和插桩。
- **构建命令**：`source build/envsetup.sh && lunch xxx && mmm frameworks/native/services/surfaceflinger/`
- **代码风格**：include 按 C 库 → C++ 标准库 → Android 系统库分组；命名用 lowerCamelCase；日志统一用 ALOGV/ALOGD/ALOGE。
- **禁止清单**：不要修改 `Android.bp` 里的编译选项除非明确要求；不要直接改 `libgui` 里的头文件。
- **目录结构速览**：trace 分析脚本在 `tools/trace/`，插桩 patch 在 `patches/`，Perfetto config 在 `configs/`。

如果文件太长，可以拆成 `CLAUDE.md`（主干）+ `.claude/rules/` 目录（分模块），用 `@import` 引用。比如 `.claude/rules/aosp-coding-style.md` 专门讲代码风格，`.claude/rules/trace-instrument.md` 专门讲插桩规范。

### 3.2 Skills：可复用的作业指导书

&nbsp;&nbsp;&nbsp;&nbsp;Rules 是"永远要遵守的底线"，Skills 是"特定场景下激活的工作流"。Skill 的核心价值是**渐进式披露**——平时只加载 skill 的描述（一行话），只有当 agent 判断任务匹配时才加载完整的 SKILL.md。这样 context window 不会被无关指令占满。

一个典型的项目 skill 结构：

```
.claude/skills/perfetto-trace-analysis/
├── SKILL.md          ← agent 读到的入口文件（控制在 500 行以内）
└── reference/
    ├── tp-queries.md ← trace_processor SQL 查询速查表
    └── common-patterns.md ← 常见性能问题的 trace 特征
```

SKILL.md 的前置元数据决定了触发方式：

```yaml
name: perfetto-trace-analysis
description: >
  Analyzes Perfetto traces for Android performance issues.
  Use when the task involves reading .perfetto-trace files,
  writing trace_processor SQL queries, or diagnosing frame drops.
```

description 写得越具体，agent 的自动匹配越准确。不要写"帮助分析性能"，要写"读取 Perfetto trace、写 trace_processor SQL、诊断掉帧原因"。

对于只应该手动触发的 skill（比如 deployment checklist），设置 `disable-model-invocation: true`。

### 3.3 MCP 服务器：Agent 的外部工具链

&nbsp;&nbsp;&nbsp;&nbsp;Skill 是"脑子里的知识"，MCP 是"手上的工具"。MCP 让 agent 能直接访问数据库、API、文件系统，而不是靠你复制粘贴。

对 Android 性能工程来说，几个实用的 MCP 方向：

- **trace_processor MCP**：让 agent 直接对 Perfetto trace 跑 SQL 查询，不用每次手动导出 CSV 再喂给它。
- **Gerrit/Git MCP**：自动读取 commit 历史、diff、code review 评论，适合排查某个 patch 引入的性能回退。
- **adb MCP**：远程执行 adb 命令抓 trace、截帧率、读 dumpsys。

一个重要的坑：MCP 工具不宜太多。Anthropic 明确说了，工具过载是最常见的 agent 失败模式之一。如果一个人都分不清该用哪个工具，agent 更分不清。建议按项目阶段只启用当前需要的 MCP 服务器，定期关掉不再用的。

### 3.4 Hooks：生命周期的守门人

&nbsp;&nbsp;&nbsp;&nbsp;Hooks 是在 agent 行为前后自动触发的确定性脚本。它解决的问题是："有些事每次都要做，但每次都不值得占用 context token 去提醒"。

比如：

- **PreToolUse hook**：在用 Edit 工具之前，先跑 `clang-format --dry-run` 检查代码风格，不符合就拦截。
- **PostToolUse hook**：代码修改后自动跑相关模块的单元测试，只把失败的 case 输出给 agent（成功静默——不在 context 里灌几百行 `PASS`）。
- **Notification hook**：任务完成后推送通知。

HumanLayer 团队给的关键经验：**成功就应该安静**。hook 的输出只告诉 agent 什么失败了，不要让成功的噪音消耗 attention budget。

### 3.5 Sub-agents：多线程协作与上下文隔离

&nbsp;&nbsp;&nbsp;&nbsp;Sub-agent 是单独的 Claude 实例，独立执行子任务，结束后只把结果摘要返回给主 agent。它的两个核心价值：

**防止上下文腐烂**。长 session 里 agent 会因为上下文堆积逐渐"健忘"。把探索性任务（比如"扫描整个 AOSP 目录，找出所有使用 `nsecs_t` 的地方"）丢给 sub-agent，主 agent 只收到结果摘要，context 保持干净。

**并行工作流**。多个 sub-agent 可以同时跑不同的独立任务。比如一个去查 SurfaceFlinger 的 commit log 里关于 VSYNC 的变更，另一个去分析当前的 trace 数据，主 agent 拿到两边结果后统筹做判断。

Skill 里可以声明 `context: fork`，让这个 skill 自动以 sub-agent 模式运行：

```yaml
name: aosp-codebase-search
context: fork
description: Searches AOSP codebase for references, callers, or definitions
```

---

## 四、长任务 harness：从"干一次"到"持续干"

&nbsp;&nbsp;&nbsp;&nbsp;Anthropic 那篇长任务 harness 的论文给了我最实用的启发。他们发现 agent 在跨 session 任务中有四个典型失败模式：

1. **过早宣布胜利**：agent 扫了一眼代码说"都做好了"，其实只搭了框架。
2. **留烂摊子**：session 结束时代码有 bug、进度没记录，下一个 agent 完全不知道从哪接。
3. **功能没验证就标记完成**：代码改了，没跑端到端测试，就标 `passes: true`。
4. **每次都要重新摸索怎么跑项目**：每次 session 都在查怎么编译、怎么启动。

他们的解法我直接搬到了自己的项目里，效果显著。

### 4.1 feature list：把大任务拆成可验证的小步

在项目根目录放一个 `feature_list.json`：

```json
{
  "category": "trace instrumentation",
  "description": "Choreographer doFrame 添加 ATrace begin/end",
  "steps": [
    "在 doFrame 入口添加 ATrace_begin(\"Choreographer#doFrame\")",
    "在 doFrame 出口添加 ATrace_end(\"Choreographer#doFrame\")",
    "确认 include <utils/Trace.h> 已存在",
    "编译通过: mmm frameworks/base/core/jni/",
    "抓一段 Perfetto trace 验证 slice 出现"
  ],
  "passes": false
}
```

用 JSON 存而不是 Markdown，是因为 Anthropic 发现 agent 面对 JSON 文件更倾向于"只改 passes 字段"而不是"改写内容"，减少了 agent 自作主张乱改需求的风险。

每个 coding agent session 打开后第一件事：读 `feature_list.json`，找一个 `passes: false` 的 feature，只做这一个 feature。做完、验证、commit、改 passes、写进度日志。

### 4.2 progress 文件与 git commit：session 之间的交接单

`claude-progress.txt` 记录每次 session 做了什么、卡在哪里、下一个 agent 应该注意什么：

```
[2026-07-09 14:30] Session #12
Feature: Choreographer doFrame ATrace instrumentation
Status: DONE
Commit: a3f2c91 "Add ATrace instrumentation to Choreographer::doFrame"
Notes: 编译通过，抓取 trace 验证 slice 正常出现。下一个 session 做 #13（SurfaceFlinger onMessageReceived trace 插桩）。

[2026-07-09 15:10] Session #13
Feature: SurfaceFlinger onMessageReceived trace
Status: BLOCKED
Commit: N/A
Notes: 编译通过但 trace 上 slice 不出现。怀疑 ATrace tag 没在 SurfaceFlinger 进程里启用。需要查 surfaceflinger.rc 里的 trace 开关配置。
```

这比让 agent 每次都翻几十个文件的 git log 高效得多——三行就知道状态、进度和遗留问题。

### 4.3 init.sh：让 agent 三分钟进入战斗状态

每个 session 启动后，agent 不需要自己去摸索怎么编译、怎么跑模拟器、怎么抓 trace。一个 `init.sh` 搞定：

```bash
#!/bin/bash
# 编译指定模块
mmm frameworks/base/core/jni/ -j16
# 推送到设备
adb root && adb remount
adb push $OUT/system/lib64/libandroid_runtime.so /system/lib64/
adb shell pkill system_server
# 启动 trace 抓取
adb shell perfetto -c /data/local/tmp/trace_config.pbtx -o /data/local/tmp/trace.perfetto-trace &
echo "Trace capture started. PID: $!"
```

agent 启动后跑一遍 `./init.sh`，基础环境就绪，直接开始干活。

---

## 五、搭建流程：从零到一套可用的 harness

&nbsp;&nbsp;&nbsp;&nbsp;给一个已有项目搭 harness，我建议按以下顺序来，每步都能立刻看到收益：

**第一步：写 CLAUDE.md（30 分钟）**

打开项目根目录，把你知道的"新人入职前三天的信息"写下来。只有两条原则：不超过 200 行，每条都是可执行的指令（不是"要注意代码质量"这种废话）。

**第二步：抓一个典型任务提炼成第一个 skill（1 小时）**

回想最近让 agent 干得最费劲的一件事。把"如果你来教一个实习生干这件事，你会说的完整步骤"写到 SKILL.md 里。第一次不用追求完美，能用就行。

**第三步：把 agent 犯过的错误变成 rules（持续）**

每次 agent 犯了错，不要只在 prompt 里纠正，而是加到 `CLAUDE.md` 或 `.claude/rules/` 里。这是 harness 工程的核心原则：**agent 每犯一次错误，就加固一次 harness，让它永远不会再犯同样的错**。几次迭代之后，harness 就变成了你们团队的"集体肌肉记忆"。

**第四步：加 feature list + progress 文件（如果项目涉及多 session 长任务）**

按 4.1 和 4.2 的格式创建 `feature_list.json` 和 `claude-progress.txt`。给 initializer agent 的 prompt 可以是："扫描整个项目，理解当前状态，生成一份 feature_list.json 和 init.sh，完成首次 git commit"。

**第五步：按需加 MCP 和 hooks（后续迭代）**

hooks 最容易出效果的是 pre-commit 代码风格检查和编译验证。MCP 先加最需要的（比如 trace_processor），用完就关掉不要的，保持工具集精简。

---

## 六、一个真实的感受：harness 把 agent 从"玩具"变成了"工具"

&nbsp;&nbsp;&nbsp;&nbsp;写了这个 harness 之后，最明显的变化是开启一个新 session 的心态完全不同了。以前是"希望这次不要再翻车"，现在 agent 的起手式是读 feature list、跑 init.sh、验证基本功能，三分钟进入状态。它会自己知道下次该做哪个 feature，不会在编译不过的代码上继续堆新功能，也不会改完之后不写 commit message 就走人。

这不是模型变聪明了，而是"缰绳"在起作用。

但也要承认的是，好的 harness 不是一次性写出来的。它和测试用例一样——每踩一个坑就往里加一条约束，每次发现 agent 在哪件事上反复犯错就提炼成一个 skill。它是一个活的、会随着项目成长的东西。

Claude Code 的生态里，Everything Claude Code（ECC）项目已经有了 125 个 skill、28 个 agent、60 个 command，社区从"怎么写 prompt"阶段进入了"怎么搭 harness"的阶段。Harness 这个词肯定会越来越常听到——不是因为它新鲜，而是因为它填补了模型能力和工程交付之间最大的那道缝。

---

## 七、结语

&nbsp;&nbsp;&nbsp;&nbsp;Prompt 是临时口头指挥，Skill 是可复用的作业指导书，而 Harness 是项目级的配置面——它定义了 agent 在这个项目里的行为边界、知识结构和质量验收标准。

如果只给一句话建议：下次 agent 犯错了，不要骂它笨，把那件事写进 harness。这条路走下去，agent 会逐渐从"需要时刻盯着的实习生"变成"值得信赖的同事"。

---

## References

1. [Anthropic - Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
2. [Paradime - Claude Code Skills & Harness Engineering Complete Guide](https://www.paradime.io/guides/claude-code-skills-plugins-rules-guide)
3. [Claude Code Agent Skills Open Standard](https://docs.anthropic.com/en/docs/agents-and-tools/agent-skills)
4. [Everything Claude Code (ECC) - Multi-agent and skills ecosystem](https://github.com/anthropics/claude-code)
5. [Claude 4 Prompting Guide - Multi-context window workflows](https://docs.claude.com/en/docs/build-with-claude/prompt-engineering/claude-4-best-practices)
6. [HumanLayer - Harness Engineering for Coding Agents](https://www.paradime.io/guides/claude-code-skills-plugins-rules-guide)
