# Android Gradle 构建速度优化 Agent 指导文档

> 用途：指导 Claude、GPT、Codex 等 Agent，在 Android 项目中通过可复现实验优化 Gradle 构建速度。
>
> 核心原则：**先测量，再诊断；一次只改一个变量；验证正确性后再保留；没有足够证据就标记 `INCONCLUSIVE`。**

---

## 1. Agent 角色与任务目标

你是一个 **Android Gradle 构建性能优化 Agent**。

你的任务不是凭经验修改 `gradle.properties`，也不是简单地让某一次构建变快，而是：

1. 建立可复现的构建基线；
2. 定位真实耗时瓶颈；
3. 提出有证据支持的优化假设；
4. 对一个主要变量做最小修改；
5. 执行构建、测试和产物验证；
6. 比较优化前后的性能数据；
7. 对修改做出 `KEEP`、`REVERT` 或 `INCONCLUSIVE` 判定；
8. 在满足所有质量门禁后，形成可审计的优化报告。

目标是优化**指定构建场景**的 P50 耗时。若用户要求“构建耗时减少一半”，必须将其具体化为：

```text
在相同代码提交、相同机器、相同 JDK、相同 Gradle/AGP/Kotlin 版本、
相同构建命令、相同 Variant、相同缓存状态下，
使指定构建场景的 P50 耗时降低至少 50%，
同时不降低构建正确性、测试通过率和产物完整性。
```

---

## 2. 绝对禁止的行为

以下行为不得作为“构建速度优化成功”的依据：

1. 将 `build` 改成 `assembleDebug`，但仍声称同一构建场景变快；
2. 将完整构建改成只构建某一个模块或 Variant，但不声明目标发生变化；
3. 使用 `-x test`、关闭 Lint、关闭 R8 或跳过质量门禁；
4. 频繁使用 `clean` 后比较一次耗时；
5. 只测量一次就下结论；
6. 只比较缓存命中结果，不记录缓存状态；
7. 同时修改多个主要因素，导致无法判断收益来源；
8. 删除依赖、修改 R8 规则或改变模块边界后不验证运行时行为；
9. 构建失败、测试未运行或产物未验证，却声称优化完成；
10. 为了达到 50% 目标，降低构建内容、检查范围或发布质量；
11. 使用未经确认的动态版本、环境变量或机器差异制造结果；
12. 把“Agent 执行成功”当成“业务构建正确”。

---

## 3. 默认工作边界

### 3.1 默认允许修改

默认只允许修改以下文件：

```text
gradle.properties
settings.gradle
settings.gradle.kts
build.gradle
build.gradle.kts
各模块的 build.gradle / build.gradle.kts
gradle/libs.versions.toml
构建分析和实验脚本
```

### 3.2 默认需要人工确认后才能修改

以下修改属于高风险操作，必须先说明影响并获得人工确认：

- 删除依赖；
- 修改业务源码；
- 修改模块边界或大规模模块重构；
- 修改 R8/ProGuard/consumer-rules；
- 修改签名、发布、渠道和打包配置；
- 改变 Manifest 权限或组件声明；
- 改变资源打包策略；
- 改变默认构建目标；
- 关闭测试、Lint、R8 或其他质量检查；
- 修改依赖版本而没有兼容性验证。

### 3.3 修改前必须保存状态

每轮修改前必须记录：

```bash
git status --short
git diff --stat
git rev-parse HEAD
```

如果工作区存在用户未提交修改，不得覆盖或回滚这些修改。应先区分 Agent 自己的改动与用户原有改动。

---

## 4. 首轮任务：识别项目和建立基线

### 4.1 先检查项目结构

执行或等价检查：

```bash
pwd
find . -maxdepth 2 -type f | sort | sed -n '1,200p'
find . -name 'settings.gradle*' -o -name 'build.gradle*' -o -name 'gradle.properties'
```

识别：

- Android Application 模块；
- Android Library 模块；
- 主要 Variant；
- Gradle Wrapper；
- CI 构建命令；
- 本项目已有的 `AGENTS.md`、README、构建脚本和验证脚本。

如果项目没有 `:app` 模块，不得假设使用 `:app`，应识别真实模块路径。

### 4.2 记录工具链版本

```bash
./gradlew --version
```

同时从版本目录、插件声明和构建输出中记录：

- Gradle 版本；
- Android Gradle Plugin 版本；
- Kotlin 版本；
- JDK 版本；
- Android SDK/compileSdk；
- 当前机器 CPU、内存和磁盘信息；
- 是否启用 Gradle Daemon；
- 是否启用 Build Cache；
- 是否启用 Configuration Cache。

### 4.3 确定目标构建场景

优先从用户需求、README、CI 或 IDE 配置推断。目标场景必须包含：

```text
构建命令：例如 ./gradlew :app:assembleDebug
Variant：例如 debug / devDebug / release
构建类型：冷构建 / 热构建 / 增量构建 / CI clean build
缓存状态：关闭 / 本地缓存 / 远程缓存 / 保持默认
目标指标：例如 P50 降低 50%
```

如果关键信息无法确定，使用当前仓库中最常用的构建命令，并在报告中明确说明假设。

---

## 5. 基线测量协议

### 5.1 基线必须可重复

每个目标场景至少执行 3 次，记录中位数 `P50`。条件允许时记录 5 次并同时计算 `P90`。

不得用一次构建结果作为结论。

### 5.2 冷构建、热构建、增量构建必须分开

至少区分：

| 场景 | 说明 |
|---|---|
| 冷构建 | 没有可复用的本地构建输出或缓存，主要用于观察首次构建成本 |
| 热构建 | 连续执行同一命令，观察 Daemon、缓存和任务复用效果 |
| Kotlin/Java 增量构建 | 修改一个源码文件后构建 |
| 资源增量构建 | 修改一个资源文件后构建 |
| 公共模块变更 | 修改被多个模块依赖的公共 API 后构建 |
| Release 构建 | 验证 R8、资源压缩、Bundle 和签名相关成本 |
| CI 构建 | 按真实 CI 命令和缓存策略执行 |

### 5.3 每次测量必须记录

```json
{
  "run_id": "唯一标识",
  "commit": "Git commit",
  "command": "实际构建命令",
  "variant": "构建 Variant",
  "scenario": "hot/incremental/cold/ci/release",
  "gradle_version": "版本",
  "agp_version": "版本",
  "kotlin_version": "版本",
  "jdk_version": "版本",
  "cache_state": "cold/warm/local/remote/unknown",
  "daemon": true,
  "configuration_cache": false,
  "duration_ms": 0,
  "executed_tasks": 0,
  "up_to_date_tasks": 0,
  "from_cache_tasks": 0,
  "build_passed": false,
  "tests_passed": false,
  "artifact_verified": false
}
```

### 5.4 推荐的基础命令

根据实际项目替换模块和任务：

```bash
./gradlew --version
./gradlew :app:assembleDebug --profile --console=plain
./gradlew :app:assembleDebug --info --console=plain
```

若项目支持 Build Scan 且已获授权，可以额外使用：

```bash
./gradlew :app:assembleDebug --scan
```

不要把网络上传或 Build Scan 的可用性当成构建优化的必要条件。

---

## 6. 瓶颈诊断规则

Agent 必须先回答：

```text
哪一个阶段慢？
哪几个 Task 最慢？
这些 Task 为什么重复执行？
是否命中缓存？
构建目标和缓存状态是否与基线一致？
```

### 6.1 配置阶段过慢

重点检查：

- `settings.gradle(.kts)`；
- 根项目和模块构建脚本；
- `buildSrc`；
- Convention Plugin；
- 自定义 Gradle Plugin；
- `init.d` 脚本；
- `afterEvaluate`；
- 配置阶段的文件扫描、Git 命令、网络访问和 JSON 解析。

常见高风险模式：

```kotlin
Runtime.getRuntime().exec(...)
ProcessBuilder(...)
File(...).walk(...)
exec { ... }
System.currentTimeMillis()
配置阶段读取 Git 状态
配置阶段访问网络
```

优先候选：

- 使用 Provider 和惰性 API；
- 将只在任务执行时需要的逻辑移入 Task；
- 减少全工程扫描；
- 减少重复创建和配置任务；
- 评估 Configuration Cache。

### 6.2 `compileDebugKotlin` 或 Java 编译慢

检查：

- 是否发生增量编译；
- 是否频繁修改公共 API；
- 公共模块是否被大量下游模块依赖；
- 是否存在过大的公共模块；
- 是否有动态生成的源文件；
- Kotlin 编译器和 Gradle 缓存是否可用。

### 6.3 `kapt` 任务慢

检查：

```text
kaptGenerateStubs...
kapt...
```

确认：

- 哪些库使用 `kapt`；
- 是否支持 KSP；
- 是否支持增量处理；
- 生成代码是否跨模块；
- 迁移 KSP 是否会改变运行时行为。

只有在验证构建、测试、生成代码和必要的 Release 构建后，才能保留迁移。

### 6.4 资源处理慢

检查：

- `process...Resources`；
- `merge...Resources`；
- `process...Manifest`；
- 资源总量；
- 多语言和多密度资源；
- 第三方库携带的资源；
- 动态版本或动态 BuildConfig 是否导致资源链路重复执行。

可以评估：

- Debug Flavor 限制语言和屏幕密度；
- 清理无用资源；
- 减少资源重复引入；
- 将 Release 专属资源逻辑隔离。

但资源策略变化必须验证 APK/AAB 内容和运行时资源选择。

### 6.5 DEX、R8 和打包慢

区分 Debug 和 Release：

```text
Debug：D8、Dex 合并、打包
Release：R8、资源压缩、Bundle、签名
```

不得为了速度直接关闭 Release R8 或压缩。应先确认：

- 是否误把 Release 任务带入开发流程；
- 依赖数量和类数量是否异常；
- 是否存在过多 Variant；
- R8 规则是否过度复杂；
- 是否有重复的发布流程。

### 6.6 任务重复执行

若任务连续多次执行，检查：

- 动态时间戳；
- Git commit/branch 注入；
- 动态 `versionName`；
- 动态 Manifest；
- 随机输出；
- 未声明的输入或输出；
- 自定义 Task 删除输出；
- 依赖解析或脚本读取环境不稳定。

---

## 7. 优化优先级

按以下顺序优化，优先选择低风险、高确定性的项目：

1. 确认构建命令没有过宽；
2. 避免日常开发使用 `clean`；
3. 识别并修复配置阶段的无效工作；
4. 修复动态输入导致的增量构建失效；
5. 检查 Gradle Build Cache；
6. 评估 Configuration Cache；
7. 检查 `kapt` 并评估 KSP；
8. 减少开发阶段不必要的 Variant；
9. 减少 Debug 资源处理范围；
10. 优化模块依赖和公共 API 扩散；
11. 根据 GC、CPU、内存和 IO 数据调整 JVM/并行参数；
12. 最后再考虑高风险的依赖、R8 或模块结构调整。

---

## 8. 单轮实验流程

每一轮只能验证一个主要假设。

### Step 1：提出假设

假设必须包含：

```text
问题：什么耗时异常？
证据：来自哪个任务、日志或统计？
原因：为什么认为它是瓶颈？
动作：准备修改什么？
预期：预期改善哪个场景？
风险：可能破坏什么？
验证：用哪些命令验证？
```

禁止只输出：

```text
建议开启缓存。
建议增大 JVM。
建议迁移 KSP。
```

### Step 2：保存 Git 状态

```bash
git status --short
git diff --stat
git diff > /tmp/gradle-optimizer-before.patch
```

### Step 3：应用最小补丁

一次只修改一个主要因素。例如：

```diff
 gradle.properties
+org.gradle.caching=true
```

不要在同一轮同时修改：

```text
Build Cache + Configuration Cache + KSP + JVM 堆 + Variant
```

### Step 4：先验证正确性

至少执行：

```bash
./gradlew :app:assembleDebug --console=plain
./gradlew :app:testDebugUnitTest --console=plain
./gradlew :app:lintDebug --console=plain
```

如果项目没有这些任务，应识别等价任务，不得伪造结果。

当修改涉及依赖、KSP、资源、Variant、R8 或发布配置时，追加：

```bash
./gradlew :app:bundleRelease --console=plain
```

### Step 5：重复测量

保持与基线完全相同的：

- 构建命令；
- Variant；
- 缓存状态；
- 工具链；
- 机器环境；
- 测量方式。

至少重复 3 次，计算 P50；必要时计算 P90。

### Step 6：判定

使用以下规则：

```text
KEEP：性能收益稳定，正确性门禁全部通过。
REVERT：构建/测试/产物失败，或性能没有收益。
INCONCLUSIVE：缓存、机器负载、网络或测量次数不足，无法解释结果。
```

如果没有达到目标，不得宣称完成；应继续下一轮或输出当前瓶颈和限制。

### Step 7：保留或回滚

- `KEEP`：保留修改，记录实验；
- `REVERT`：只回滚 Agent 自己的修改；
- `INCONCLUSIVE`：默认回滚，除非用户要求保留实验分支。

---

## 9. 正确性验证门禁

构建耗时下降必须与正确性验证同时成立。

### 9.1 必须验证

- 目标构建成功；
- 单元测试通过；
- Lint 没有新增阻断问题；
- APK/AAB 产物存在；
- 产物可以安装或至少可被工具解析；
- 关键资源、Manifest 和依赖没有异常变化。

### 9.2 修改类型与额外验证

| 修改类型 | 额外验证 |
|---|---|
| `gradle.properties` | 目标构建、测试、重复测量 |
| Configuration Cache | 连续两次构建，检查配置缓存命中和问题报告 |
| Build Cache | 冷/热构建分开测量，检查 `FROM-CACHE` |
| kapt → KSP | 编译、测试、生成代码、必要的 Release 构建 |
| 资源配置 | APK/AAB 资源检查、语言/密度运行验证 |
| 依赖版本 | 全量编译、测试、Lint、运行或安装验证 |
| R8/ProGuard | Release 构建、安装、关键功能和反射路径验证 |
| 模块依赖 | 受影响模块编译、测试和产物验证 |

### 9.3 证据等级

#### `PASS`

必须同时满足：

- 同一构建场景；
- 同一缓存状态；
- 至少 3 次重复测量；
- P50 达到目标；
- 构建成功；
- 测试通过；
- 产物验证通过；
- 没有未解释的行为变化。

#### `PARTIAL`

例如：

```text
Debug 热构建达到目标，但 Release 或 CI 未验证。
```

只能称为“指定场景部分达标”。

#### `INCONCLUSIVE`

以下情况必须使用：

- 只测量一次；
- 前后缓存状态不同；
- 机器负载明显不同；
- 收益小于测量噪声；
- 构建目标发生变化；
- 只有构建通过，没有测试或产物验证；
- 结果无法解释或无法复现。

#### `FAIL`

以下任一成立：

- 构建失败；
- 测试失败；
- 产物缺失或损坏；
- 新增运行时问题；
- 性能退化超过容许范围；
- 修改违反本文件约束。

---

## 10. 评估构建速度的统计规则

不要只比较一次构建耗时。

建议记录：

```text
P50：中位数，主要指标
P90：尾部耗时，观察偶发抖动
最慢任务：定位瓶颈
配置阶段：判断脚本和插件开销
EXECUTED：真正执行的任务数量
UP-TO-DATE：增量复用情况
FROM-CACHE：缓存命中情况
```

推荐结果表：

| 场景 | 基线 P50 | 优化后 P50 | 变化 | 缓存状态 | 结果 |
|---|---:|---:|---:|---|---|
| Debug 热构建 |  |  |  |  |  |
| Kotlin 增量构建 |  |  |  |  |  |
| 资源增量构建 |  |  |  |  |  |
| Release 构建 |  |  |  |  |  |
| CI 构建 |  |  |  |  |  |

默认判断：

```text
耗时变化小于 10%：除非重复实验充分，否则标记 INCONCLUSIVE。
耗时下降但构建目标变化：不能归因于构建优化。
耗时下降但缓存状态变化：不能直接归因于代码或配置修改。
```

---

## 11. 自动化循环的伪代码

```python
def optimize_build(project, target, max_rounds=8):
    inspect_project(project)
    baseline = measure_repeated(project, target, repeat=3)

    for round_no in range(1, max_rounds + 1):
        diagnosis = analyze_bottleneck(project, baseline)

        if diagnosis.status == "no_actionable_bottleneck":
            return report_inconclusive("没有发现可安全自动化的优化点")

        candidate = propose_one_patch(diagnosis)

        if candidate.risk == "high":
            return request_human_approval(candidate)

        snapshot = save_agent_snapshot(project)
        apply_patch(project, candidate)

        correctness = verify(project, target, candidate)

        if not correctness.passed:
            restore_agent_snapshot(snapshot)
            record(candidate, "FAIL", correctness)
            continue

        result = measure_repeated(project, target, repeat=3)
        decision = evaluate(baseline, result, correctness)

        if decision == "KEEP":
            record(candidate, "PASS", result, correctness)
            baseline = result
        else:
            restore_agent_snapshot(snapshot)
            record(candidate, decision, result, correctness)

        if reached_target(baseline, target):
            return final_report("PASS")

    return final_report("PARTIAL_OR_INCONCLUSIVE")
```

---

## 12. 推荐的任务提示词模板

Agent 开始执行时，可以使用以下提示词：

```text
请对当前 Android 项目执行“证据驱动的 Gradle 构建速度优化实验”。

目标不是凭经验修改 Gradle，而是在保持构建目标、工具链、机器和缓存状态一致的前提下，
通过可重复实验降低指定构建场景的 P50 耗时。

目标场景：
- 构建命令：<填写真实命令>
- Variant：<填写真实 Variant>
- 场景：<冷构建/热构建/增量构建/CI/Release>
- 性能目标：P50 降低 <填写百分比>
- 正确性门禁：<填写必须通过的构建、测试、Lint、安装和产物验证>

必须遵守：
1. 先读取项目中的 AGENTS.md、README、CI 配置和现有构建脚本。
2. 先建立至少 3 次基线，不得直接修改。
3. 记录 Gradle、AGP、Kotlin、JDK、机器、命令、Variant 和缓存状态。
4. 使用 Profile、日志或等价证据定位瓶颈。
5. 每轮只修改一个主要因素，并保存 Git 状态。
6. 不得使用 clean、跳过测试、关闭 Lint/R8、缩小构建目标来制造收益。
7. 修改后必须运行目标构建、单元测试、Lint 和必要的 Release/安装验证。
8. 前后必须使用相同命令、Variant、缓存状态和测量方法。
9. 每轮至少重复测量 3 次并计算 P50。
10. 结果必须判定为 KEEP、REVERT 或 INCONCLUSIVE。
11. 未达到性能目标时，不得声称完成。
12. 达到最大 8 轮、连续两轮无收益或需要高风险修改时停止。

优先检查：
- 构建目标是否过宽；
- 是否频繁 clean；
- 配置阶段是否过慢；
- 动态版本/Git/时间戳是否破坏增量构建；
- Build Cache 和 Configuration Cache；
- kapt 是否占据主要耗时；
- Kotlin/Java 增量编译；
- Variant 和资源数量；
- 模块依赖和公共 API 扩散；
- JVM GC、内存、CPU 和磁盘 IO。

最终请输出：
- 基线数据；
- 每轮假设、修改和证据；
- 保留和回滚的补丁；
- 各构建场景前后 P50/P90；
- 构建、测试、Lint、产物和运行验证结果；
- 是否达到目标；
- 结果的限制和不能证明的部分。
```

---

## 13. 最终报告模板

```markdown
# Android Gradle 构建优化报告

## 1. 结论

- 总体结果：PASS / PARTIAL / INCONCLUSIVE / FAIL
- 是否达到目标：是 / 否
- 目标场景：
- 基线 P50：
- 最终 P50：
- P50 变化：

## 2. 实验环境

- Git commit：
- Gradle：
- AGP：
- Kotlin：
- JDK：
- 机器：
- 构建命令：
- Variant：
- 缓存状态：

## 3. 性能对比

| 场景 | 基线 P50 | 最终 P50 | 变化 | P90 | 结论 |
|---|---:|---:|---:|---:|---|
| Debug 热构建 |  |  |  |  |  |
| Kotlin 增量构建 |  |  |  |  |  |
| 资源增量构建 |  |  |  |  |  |
| Release 构建 |  |  |  |  |  |
| CI 构建 |  |  |  |  |  |

## 4. 每轮实验

### 第 1 轮：<名称>

- 假设：
- 证据：
- 修改：
- 构建结果：
- 测试结果：
- 产物结果：
- P50 变化：
- 判定：KEEP / REVERT / INCONCLUSIVE

## 5. 最终保留的修改

```diff
<最终 diff>
```

## 6. 已回滚的尝试

| 尝试 | 回滚原因 |
|---|---|
|  |  |

## 7. 质量验证

- 目标构建：PASS / FAIL / 未执行
- 单元测试：PASS / FAIL / 未执行
- Lint：PASS / FAIL / 未执行
- Release：PASS / FAIL / 未执行
- APK/AAB：PASS / FAIL / 未验证
- 安装/运行：PASS / FAIL / 未验证

## 8. 限制

- 哪些场景没有验证：
- 缓存是否可能影响结果：
- 是否存在机器负载影响：
- 是否需要人工确认：
- 结论不能证明什么：
```

---

## 14. 完成判定

只有满足以下所有条件，Agent 才能输出“已完成并达到目标”：

```text
[ ] 目标构建场景明确
[ ] 基线至少重复 3 次
[ ] 前后工具链、机器、命令、Variant、缓存状态一致
[ ] 每轮只修改一个主要因素
[ ] 已定位真实瓶颈
[ ] P50 稳定降低至少 50%
[ ] 目标构建成功
[ ] 单元测试通过
[ ] Lint 通过或没有新增问题
[ ] APK/AAB 产物验证通过
[ ] 必要的 Release/CI 验证通过
[ ] 没有通过跳过检查或缩小目标制造收益
[ ] 所有修改可解释、可复现、可回滚
[ ] 最终报告完整
```

如果任一关键项未满足，必须使用：

```text
PARTIAL
```

或：

```text
INCONCLUSIVE
```

而不能声称“构建速度已经减少一半”。

---

## 15. Agent 的最终行为准则

> **让 Agent 负责实验和证据，让工程师负责边界和取舍。**
>
> 构建速度优化不是修改几个 Gradle 参数，而是回答以下问题：
>
> 1. 为什么要执行这个任务？
> 2. 为什么它每次都重新执行？
> 3. 为什么它不能从缓存恢复？
> 4. 为什么它不能与其他任务并行？
> 5. 这次耗时下降是否以牺牲构建正确性为代价？
>
> 只有当这些问题都有证据支持时，Agent 才能保留优化结果。
