# Android 中 VSYNC-app、VSYNC-sf、VSYNC-appsf 的作用和区别

这篇文章讲清楚 Android 显示系统中三个 VSYNC 信号的分工：VSYNC-app 驱动应用绘制、VSYNC-sf 驱动 SurfaceFlinger 合成、VSYNC-appsf 在特定场景下让应用和 SF 共用同一相位。看完之后，拿到一条 Perfetto trace，能直接判断当前帧的 VSYNC 调度是否合理、延迟来自哪一段。

> **分析基准**：本文流程描述、源码路径、trace 观察方法均基于 **Android 13 (AOSP, API 33)** 。VSYNC-appsf 机制从 Android 12 引入，Android 13 中 Scheduler 实现趋于稳定。不同厂商 ROM 可能在相位偏移策略和 FrameTimeline 细节上有定制，但核心架构一致。

## 目录

- [1. 为什么需要多个 VSYNC 信号](#1-为什么需要多个-vsync-信号)
- [2. VSYNC-app：驱动应用绘制](#2-vsync-app驱动应用绘制)
- [3. VSYNC-sf：驱动 SurfaceFlinger 合成](#3-vsync-sf驱动-surfaceflinger-合成)
- [4. VSYNC-appsf：应用和 SF 共用相位](#4-vsync-appsf应用和-sf-共用相位)
- [5. 三者的协作关系](#5-三者的协作关系)
  - [5.1 一帧至少经历几个 HW_VSYNC](#51-一帧至少经历几个-hw_vsync)
  - [5.2 流水线并行：每个 HW_VSYNC 同时服务多帧](#52-流水线并行每个-hw_vsync-同时服务多帧)
- [6. 实战：性能分析中的判断要点](#6-实战性能分析中的判断要点)
  - [6.1 判断是否卡顿和丢帧](#61-判断是否卡顿和丢帧)
  - [6.2 区分“应用未请求绘制”和“应用丢帧”](#62-区分应用未请求绘制和应用丢帧)
  - [6.3 判断帧延迟来源](#63-判断帧延迟来源)
  - [6.4 判断 jank 是否因 VSYNC 调度不当](#64-判断-jank-是否因-vsync-调度不当)
  - [6.5 丢帧时 VSYNC 信号的行为和系统策略](#65-丢帧时-vsync-信号的行为和系统策略)
  - [6.6 相位偏移的调优思路](#66-相位偏移的调优思路)
- [7. 相关代码路径](#7-相关代码路径)
- [8. 总结](#8-总结)

---

## 1. 为什么需要多个 VSYNC 信号

显示面板有一个硬件 VSYNC（HW_VSYNC），每个刷新周期发出一次脉冲，60Hz 屏幕约 16.6ms 一次，120Hz 约 8.3ms。但 Android 的渲染管线是流水线结构——应用先画，SurfaceFlinger 再合成，最后提交给显示硬件。如果应用和 SurfaceFlinger 在同一时刻被唤醒，应用画完的帧 SurfaceFlinger 本轮来不及合成，只能等下一个周期，白白多一帧延迟。

解决方案是给应用和 SurfaceFlinger 分别分配不同的唤醒时刻——在硬件 VSYNC 基础上加不同的相位偏移（phase offset）。这就是 VSYNC-app 和 VSYNC-sf 存在的原因。

用一个时间轴表示：

```mermaid
sequenceDiagram
    participant HW as HW_VSYNC
    participant App as VSYNC-app
    participant SF as VSYNC-sf
    participant Display as 屏幕显示

    HW->>App: +app_offset 唤醒应用
    Note over App: 应用执行 draw
    App->>SF: Buffer 入队
    HW->>SF: +sf_offset 唤醒 SurfaceFlinger
    Note over SF: SF 合成
    SF->>Display: 提交到显示硬件
    HW->>Display: 下一个 HW_VSYNC 扫描输出
```

三个信号的本质：同一个硬件时钟源，加上不同的相位偏移，生成三条独立的软件唤醒时序。

---

## 2. VSYNC-app：驱动应用绘制

### 触发对象

Choreographer。每个拥有 UI 的进程内部都有一个 Choreographer 实例，它注册到 SurfaceFlinger 的 EventThread（appEventThread）上，等待 VSYNC-app 信号。

### 触发后做什么

VSYNC-app 到达时，Choreographer 按顺序执行三类回调：

- Input callback：处理触摸事件分发
- Animation callback：执行属性动画的帧推进
- Traversal callback：触发 View 的 measure → layout → draw

draw 阶段生成 DisplayList 交给 RenderThread，RenderThread 调用 GPU 渲染，最终通过 `eglSwapBuffers` 或 `ANativeWindow_queueBuffer` 把完成的 buffer 入队到 BufferQueue。

### 相位偏移的含义

VSYNC-app 的偏移量（`VSYNC_EVENT_PHASE_OFFSET_NS` 或动态计算值）决定了应用被唤醒的时刻距离硬件 VSYNC 有多远。偏移越小，应用越早开始画；偏移越大，应用被推迟唤醒，留给它的绘制窗口越短，但能减少帧从画完到上屏的等待时间（降低显示延迟）。

### 在 Perfetto 中的观察方式

打开 trace，找到目标应用进程的主线程，观察 `Choreographer#doFrame` slice 的起始时刻——这就是 VSYNC-app 的实际触发点。对应的 counter 轨道是 `VSYNC-app`，在 SurfaceFlinger 进程下的 `EventThread` 相关轨道可以看到分发时间戳。

![Perfetto 中 VSYNC-app 触发 Choreographer#doFrame 的对应关系](trace-vsync-app-doframe对应关系.png)

---

## 3. VSYNC-sf：驱动 SurfaceFlinger 合成

### 触发对象

SurfaceFlinger 主线程。SF 注册到自己的 EventThread（sfEventThread）上，等待 VSYNC-sf 信号。

### 触发后做什么

VSYNC-sf 到达时，SurfaceFlinger 执行一次完整的合成流程：

1. **Latch buffers**：从各个 Surface 的 BufferQueue 中取出最新的已完成 buffer
2. **计算 Composition**：确定每个 layer 的位置、变换、混合模式
3. **调用 HWC validateDisplay / presentDisplay**：把 layer 集合提交给硬件合成器，决定哪些走 Device composition、哪些走 Client（GPU）composition
4. **提交帧到显示硬件**：最终画面在下一个 HW_VSYNC 时刻被扫描输出到屏幕

### 相位偏移的含义

VSYNC-sf 的偏移量（`SF_VSYNC_EVENT_PHASE_OFFSET_NS`）决定 SurfaceFlinger 在硬件 VSYNC 之后多久被唤醒。这个值需要大于 VSYNC-app 的偏移加上应用典型绘制耗时——否则 SF 被唤醒时应用还没画完，拿到的是上一帧的 buffer。

### 在 Perfetto 中的观察方式

在 SurfaceFlinger 进程主线程中，`onMessageInvalidate`（Android 12 之前）或 `commit`/`composite`（Android 13+）slice 的起始时刻就是 VSYNC-sf 的实际触发点。counter 轨道 `VSYNC-sf` 显示每次触发的时间戳。

![Perfetto 中 VSYNC-sf 触发 SurfaceFlinger composite 的对应关系](trace-vsync-sf-composite对应关系.png)

---

## 4. VSYNC-appsf：应用和 SF 共用相位

### 引入背景

Android 12 引入了 `VSYNC-appsf` 这个信号，对应代码中 `VSyncDispatch` 的 `appSf` 连接。它的出发点是：在某些场景下，app 和 SF 没必要错开两个周期。

典型场景：应用绘制极快（远小于一个 VSYNC 周期），此时如果仍然让 app 和 SF 错开一整个周期，帧从绘制完成到上屏就多等了一个周期的时间。把 app 和 SF 放到同一个 VSYNC 周期内——app 先画，SF 紧跟着合成——可以把端到端延迟从 2 帧压到 1 帧。

### 工作机制

VSYNC-appsf 不是一个独立的第三方时钟，而是一种调度策略：当系统判断应用可以在同一个 VSYNC 周期内完成绘制并让 SF 来得及合成时，Scheduler 会把应用的唤醒时刻调整到和 SF 同周期的更早位置。具体实现在 `Scheduler::calculate` 中，根据历史帧耗时预测当前帧是否能赶上同周期的 SF deadline。

从 trace 上看，当 VSYNC-appsf 生效时：
- 应用的 `Choreographer#doFrame` 和 SurfaceFlinger 的 `onMessageInvalidate`/`composite` 出现在同一个 VSYNC 周期内
- 应用 draw 结束到 SF latch 之间的间隔非常短（可能只有 1-3ms）
- 帧的总延迟从"画完后等一个周期"变成"画完后当周期就被合成"

### 与 VSYNC-app 的区别

| 维度 | VSYNC-app | VSYNC-appsf |
|------|-----------|-------------|
| 调度目标 | 应用在当前周期画，SF 下一个周期合成 | 应用和 SF 在同一周期完成 |
| 端到端延迟 | 通常 2 帧（绘制 + 合成 + 上屏） | 可压缩到 1 帧 |
| 适用条件 | 通用场景 | 应用绘制耗时足够短 |
| 风险 | 无 | 如果预测失误，app 没画完，SF 拿不到 buffer，产生 jank |

### 在 Perfetto 中的观察方式

在 `SurfaceFlinger` 进程中找到 `VSyncDispatch` 相关的 counter 轨道。`VSYNC-appsf` 作为独立轨道出现，其时间戳和 `VSYNC-sf` 在同一周期内但偏移不同。当应用使用 appsf 调度时，其 `Choreographer#doFrame` 的 `vsyncId` 和 SF composite 的 `vsyncId` 属于同一个 VSYNC period。

![Perfetto 中 VSYNC-appsf 轨道与 app/sf 同周期调度的表现](trace-vsync-appsf同周期调度.png)

---

## 5. 三者的协作关系

把三个信号放到一个完整的渲染管线中看：

```mermaid
graph LR
    A[HW_VSYNC] -->|+offset_app| B[VSYNC-app]
    A -->|+offset_sf| C[VSYNC-sf]
    A -->|+offset_appsf| D[VSYNC-appsf]
    B --> E[Choreographer 绘制]
    D --> E
    E --> F[Buffer 入队]
    F --> G[SF Latch]
    C --> G
    G --> H[HWC 合成]
    H --> I[屏幕显示]
```

正常流水线模式（VSYNC-app + VSYNC-sf）：

```
周期 N:    [App 绘制 --------]
周期 N+1:                        [SF 合成 ----] → 上屏
```

低延迟模式（VSYNC-appsf + VSYNC-sf）：

```
周期 N:    [App 绘制 --][SF 合成 ----] → 上屏
```

系统动态切换这两种模式。`Scheduler` 根据每帧的实际耗时持续更新预测模型，当连续多帧绘制耗时都远小于 deadline 时切换到 appsf 模式降低延迟；当帧耗时接近或超过 deadline 时退回到标准的两周期流水线模式保证稳定性。

### 5.1 一帧至少经历几个 HW_VSYNC

在标准流水线模式下，一个 buffer 从应用开始绘制到上屏显示，至少经历两个 HW_VSYNC 信号：

```mermaid
sequenceDiagram
    participant HW1 as HW_VSYNC #N
    participant App as 应用绘制
    participant SF as SurfaceFlinger 合成
    participant HW2 as HW_VSYNC #N+1
    participant Display as 屏幕扫描输出

    HW1->>App: 提供时钟基准，触发 VSYNC-app
    Note over App: 应用绘制 + Buffer 入队
    App->>SF: Buffer Ready
    HW2->>SF: 提供时钟基准，触发 VSYNC-sf
    Note over SF: SF Latch + 合成 + 提交
    HW2->>Display: 同一周期内开始扫描输出新帧
```

- **HW_VSYNC #N**：应用在这个周期内被唤醒并完成绘制，buffer 入队
- **HW_VSYNC #N+1**：SF 合成并提交给显示控制器，显示面板在同一个周期的扫描阶段输出新帧

注意：SF 提交帧和面板扫描输出共用同一个 HW_VSYNC 周期——HW_VSYNC #N+1 既标记"SF 开始合成"，也标记"屏幕开始新一轮扫描"，不需要再等第 N+2 个。

在 appsf 低延迟模式下，应用和 SF 在同一个 HW_VSYNC 周期内完成绘制和合成，端到端延迟压缩到一个周期。代价是对绘制耗时要求极高，预测失误会导致丢帧。

### 5.2 流水线并行：每个 HW_VSYNC 同时服务多帧

每个 HW_VSYNC 信号不只服务于一帧——它同时是上一帧的"合成上屏"触发点，也是下一帧的"应用绘制"触发点。多帧的不同阶段在时间上重叠执行：

```
HW_VSYNC:   #N           #N+1          #N+2          #N+3
             │             │             │             │
帧 F:      [App 绘制----] [SF 合成--→上屏]
帧 F+1:                   [App 绘制----] [SF 合成--→上屏]
帧 F+2:                                 [App 绘制----] [SF 合成--→上屏]
```

以 HW_VSYNC #N+1 为例，这个周期内同时发生三件事：

- 帧 F 的 SF 合成 + 提交 + 屏幕扫描输出（帧 F 走完最后一站）
- 帧 F+1 的 VSYNC-app 唤醒应用开始绘制（帧 F+1 进入管线第一级）
- 帧 F-1 的画面正在屏幕上显示（上上帧仍在扫描尾部）

这就是流水线的本质：单帧延迟是 2 个 HW_VSYNC 周期，但吞吐量仍然是每个周期产出 1 帧。延迟和吞吐量是两个独立指标——流水线牺牲了单帧延迟，换来了帧率不打折。

---

## 6. 实战：性能分析中的判断要点

### 6.1 判断是否卡顿和丢帧

#### 方法一：通过 FrameTimeline 轨道直接看（Android 12+）

Perfetto 中 SurfaceFlinger 进程下有 `Expected Timeline` 和 `Actual Timeline` 两条轨道：

1. 打开 trace，定位到 SurfaceFlinger 进程
2. 找到目标应用对应的 `Actual Timeline` 轨道
3. 每个色块代表一帧：
   - **绿色**：帧按时完成，无丢帧
   - **红色**：帧超时，产生 jank
   - **黄色**：帧延迟但被 buffer stuffing 救回，用户未感知
4. 点击红色帧，底部详情面板显示 `Jank Type`，直接告诉你丢帧原因分类（App Deadline Missed / SurfaceFlinger Deadline Missed / Display HAL 等）

![FrameTimeline 中红色丢帧和 Jank Type 详情](trace-frametimeline红色丢帧和janktype.png)

#### 方法二：通过 Choreographer 帧间隔手动判断

适用于没有 FrameTimeline 的旧版本或需要精确分析的场景：

1. 在应用主线程中找到连续的 `Choreographer#doFrame` slice
2. 测量相邻两个 `doFrame` 的起始时间间隔 ΔT
3. 判断标准（以 60Hz 为例）：
   - ΔT ≈ 16.6ms → 正常
   - ΔT ≈ 33.2ms（2 倍周期）→ 丢 1 帧
   - ΔT ≈ 49.8ms（3 倍周期）→ 丢 2 帧
   - 通用公式：丢帧数 = round(ΔT / VSYNC周期) - 1

![Choreographer#doFrame 帧间隔异常示例](trace-doframe帧间隔异常丢帧.png)

#### 方法三：通过 SurfaceFlinger 的 BufferTX 轨道判断

1. 在 SurfaceFlinger 进程中找到目标应用的 `BufferTX` 或 `Layer` 相关轨道
2. 观察 `latchBuffer` 或 `acquireBuffer` 的时间间隔
3. 如果某个 VSYNC-sf 周期内目标 layer 没有新 buffer 被 latch，说明该周期发生了丢帧
4. 对应的 `composite` slice 中可以看到该 layer 的 buffer 没有更新（`




` 标记为 stale）

![BufferTX / Layer 轨道判断目标 Layer 是否复用旧 Buffer](trace-buffertx-layer-latch判断丢帧.png)

#### 方法四：通过 GPU completion fence 判断

1. 找到应用 RenderThread 中的 `DrawFrame` slice
2. `DrawFrame` 结束不等于帧完成——GPU 可能还在异步执行
3. 找到对应的 `Fence::wait` 或 `GPU completion` 事件
4. 如果 GPU fence signal 时刻晚于下一个 VSYNC-sf 触发时刻，SF 本轮拿不到这个 buffer，丢帧

![GPU completion fence 晚于 VSYNC-sf 导致 SF 无法消费新 Buffer](trace-gpu-fence晚于vsync-sf判断丢帧.png)

#### 快速定位流程

```
打开 Perfetto trace
    │
    ├─ 有 FrameTimeline？ ──是──→ 直接看红色帧 + Jank Type
    │
    └─ 没有 ──→ 找应用主线程 Choreographer#doFrame
                    │
                    ├─ 帧间隔 > 1.5 倍 VSYNC 周期？──→ 确认丢帧
                    │
                    └─ 帧间隔正常 ──→ 检查 SF 侧是否 latch 了新 buffer
                                        │
                                        ├─ 没 latch ──→ SF 侧丢帧
                                        └─ 正常 latch ──→ 无丢帧
```

### 6.2 区分“应用未请求绘制”和“应用丢帧”

实践中最容易误判的一类问题是：屏幕连续两个 VSYNC 周期没有新画面，就直接认为应用丢帧。实际上，应用可能根本没有产生新的绘制需求——例如页面静止、动画已经结束、数据没有变化，或者业务层没有调用 `invalidate()` / `requestLayout()`。这种情况是“没有请求绘制”，不是性能意义上的丢帧。

区分时不要只看屏幕是否变化，而要沿着 **VSYNC-app → Choreographer → View 绘制 → BufferQueue → SurfaceFlinger latch** 链路逐段确认。

| 检查点 | 应用未请求绘制 | 应用请求了绘制但丢帧 |
|------|----------------|----------------------|
| VSYNC-app | 正常到达 | 正常到达，可能有多个 VSYNC 没有对应完成帧 |
| Choreographer | 没有新的 `doFrame`，或只有无绘制工作的回调 | 已收到 `doFrame`，但执行时间过长、阻塞或回调跨过 deadline |
| 主线程 / RenderThread | 没有对应的 `performTraversals`、`draw` 或 `DrawFrame` | 有对应绘制 slice，且可能超时或排队 |
| BufferQueue | 没有新的 `queueBuffer` | 有生产意图，但 queue 较晚、GPU fence 较晚，或 buffer 未及时可用 |
| SurfaceFlinger | layer 正常保持旧 buffer，通常没有异常 deadline | 目标帧的 Expected/Actual Timeline 标记 jank，或本应更新的周期没有 latch 新 buffer |
| 结论 | 内容没有变化是预期行为 | 内容应当变化但没有按 deadline 上屏，属于丢帧或延迟 |

**推荐的现场判断流程：**

1. **先确认业务是否要求画面变化。** 记录动画、滚动、触摸反馈、数据刷新、窗口变化等事件；静态页面没有新的业务状态变化时，不能仅凭屏幕画面不变判定丢帧。
2. **确认是否产生了绘制请求。** 在应用侧检查 `invalidate()`、`requestLayout()`、动画 `ValueAnimator` / `Choreographer.postFrameCallback()`、Compose 状态变更等触发点。注意：`invalidate()` 只是请求重绘，不代表一定会立即生成一个新 buffer；最终仍要以 trace 中的绘制和 buffer 事件为准。
3. **看 `doFrame` 是否到达并完成。** 没有 `doFrame` / `performTraversals` / `DrawFrame`，且没有新的业务绘制请求，通常是“未请求绘制”。如果有 `doFrame`，但主线程或 RenderThread 跨过 VSYNC deadline，则更像应用侧丢帧。
4. **核对 `queueBuffer` 和 GPU fence。** 有绘制但 `queueBuffer` 晚于 VSYNC-sf，或者 GPU completion fence 晚于 VSYNC-sf，说明应用确实尝试交付新帧，但没有及时完成。
5. **最后看 SurfaceFlinger 是否 latch。** 如果没有新的 `queueBuffer`，SF 复用旧 buffer 可能只是正常静止；如果有新 buffer 但本周期未 latch，结合 deadline 和 fence 判断是应用生产晚、GPU 未完成，还是 SF 合成侧延迟。

可以用下面的简化判定：

```text
画面没有变化
    │
    ├─ 业务是否要求这一帧发生变化？──否──→ 未请求绘制（正常静止）
    │
    └─ 是
        │
        ├─ 有新的 doFrame / draw / queueBuffer 吗？──否──→ 检查请求链路是否丢失
        │
        └─ 有
            │
            ├─ 绘制或 GPU fence 超过 VSYNC-sf deadline？──是──→ 应用侧生产晚 / 丢帧
            │
            └─ 否
                │
                ├─ queueBuffer 已完成但 SF 未 latch？──是──→ 检查 SF/HWC 侧
                └─ 已 latch 仍未按时显示？──→ 检查 SF 合成、Present 或显示侧
```

> **关键结论：** “没有新 buffer”本身不能直接证明丢帧。只有在确认应用本应产生新帧，并且存在对应的 VSYNC、绘制请求或 `doFrame`，但新 buffer 没有在 deadline 前交付时，才能把它判断为丢帧。对于静态页面或已经结束的动画，连续多个 VSYNC 没有 `queueBuffer` 是正常现象。

![应用未请求绘制时的 Perfetto 轨道示意](trace-app未请求绘制正常静止.png)

### 6.3 判断帧延迟来源

拿到一条 trace，对某一帧做延迟分析时：

1. 找到该帧的 `Choreographer#doFrame`，记录起始时间 T_app
2. 找到 SF 合成该帧的 `composite` slice，记录起始时间 T_sf
3. 找到该帧上屏的 HW_VSYNC 时刻 T_display

如果 T_sf - T_app > 一个 VSYNC 周期，说明用的是标准流水线模式（VSYNC-app + VSYNC-sf 分离）。如果 T_sf - T_app < 一个 VSYNC 周期，说明 appsf 模式生效。

### 6.4 判断 jank 是否因 VSYNC 调度不当

常见场景：

- **App 侧 jank**：`doFrame` 耗时超过一个 VSYNC 周期，下一次 VSYNC-app 到来时上一帧还没画完。在 trace 中表现为 `doFrame` 跨越了两个 VSYNC-app 时间戳。
- **SF 侧 jank**：SF 被 VSYNC-sf 唤醒时应用 buffer 还没 ready（fence 未 signal）。trace 中 SF 的 `latchBuffer` 显示 fence wait 或直接跳过该 layer。
- **appsf 预测失败**：系统切换到 appsf 模式后，某一帧绘制耗时突然增大，超过了 SF 的 deadline。表现为 SF composite 时该 layer 没有新 buffer，回退到上一帧内容，产生一帧重复。

### 6.5 丢帧时 VSYNC 信号的行为和系统策略

#### VSYNC-app 和 VSYNC-sf 会被延迟吗

不会。VSYNC-app 和 VSYNC-sf 的时钟源是硬件 HW_VSYNC，它是显示面板的物理刷新脉冲，不会因为某一帧卡顿而暂停或推迟。无论应用是否画完、SF 是否合成完，下一个 VSYNC-app 和 VSYNC-sf 照常按固定节奏触发。

用 trace 验证：在任何卡顿场景下，`VSYNC-app` 和 `VSYNC-sf` 的 counter 轨道间隔始终保持稳定（60Hz 下恒定 16.6ms），不会出现间隔拉长的情况。

![即使主线程卡顿，VSYNC-app 和 VSYNC-sf 都没有延迟现象](即使主线程卡了对应VSYNC-app&VSYNC-sf都没有延迟现象.png)

#### 系统策略：跳帧，不延迟

Android 的策略是**跳帧（drop frame）**，不是把后续所有帧顺延。具体行为分两侧看：

**App 侧——Choreographer 跳帧**

1. Choreographer 每次 `doFrame` 开始时检查当前时间与预期 VSYNC 时间戳的偏差
2. 如果上一帧 `doFrame` 耗时过长（比如花了 40ms），期间错过的 VSYNC-app 信号直接丢弃
3. Choreographer 不会补画错过的帧，而是基于最新的 VSYNC 时间戳开始下一帧
4. Logcat 中对应的日志：`Skipped N frames! The application may be doing too much work on its main thread.`

在 trace 中的表现：

```
VSYNC-app:  |----16ms----|----16ms----|----16ms----|----16ms----|
doFrame:    [========= 40ms =========]            [正常 doFrame]
                                        ↑
                                   这两个 VSYNC-app 被跳过
                                   没有对应的 doFrame
```

Choreographer 跳过中间的 VSYNC-app，直接在下一个可用的 VSYNC-app 触发新的 `doFrame`。被跳过的帧不会排队等待，直接丢弃。

![Choreographer 跳帧：doFrame 超时后跳过中间 VSYNC-app](trace-choreographer跳帧doframe超时.png)

**SF 侧——重复上一帧内容**

1. VSYNC-sf 正常触发，SF 照常执行合成流程
2. 如果目标 layer 的 BufferQueue 中没有新 buffer（应用没画完），SF 不会等待，而是用该 layer 上一帧的 buffer 继续合成
3. 屏幕上表现为该区域画面静止一帧（重复帧），其他 layer 不受影响
4. SF 的合成周期不会因为某个应用卡顿而推迟

![SF 侧丢帧：layer 无新 buffer 时重复上一帧](trace-sf侧丢帧layer无新buffer重复帧.png)

#### 为什么是跳帧而不是延迟

两个原因：

- **显示硬件不等人**：面板按固定刷新率扫描，每个 HW_VSYNC 周期必须有一帧内容送出去。如果没有新帧，硬件显示上一帧内容——这是硬件层面的约束，软件无法改变。
- **延迟会雪崩**：如果选择"延迟后续所有帧"，一次 40ms 的卡顿会让后面所有帧都推迟，用户感知到的不是"卡了一下"而是"整体变慢了"。跳帧策略保证卡顿是局部的——丢几帧后立刻恢复正常节奏。

#### Trace 中确认跳帧的方法

1. 找到卡顿的 `doFrame`，测量其耗时 T_cost
2. 计算跳帧数：`N = floor(T_cost / VSYNC周期) - 1`
3. 验证：下一个 `doFrame` 的起始时刻应该在卡顿帧结束后的第一个 VSYNC-app 触发点，中间没有 `doFrame` 出现
4. 对应 SF 侧：在跳过的那几个 VSYNC-sf 周期内，该 layer 的 buffer 状态为 stale（未更新）

### 6.6 相位偏移的调优思路

在自定义 ROM 或特定设备上做性能调优时，VSYNC 相位偏移是一个可调参数：

- 降低 app offset → 应用更早被唤醒，绘制窗口更长，适合重负载 UI（如复杂列表滚动）
- 增大 app offset → 压缩从绘制完成到上屏的等待时间，降低触摸响应延迟
- 降低 sf offset → SF 更早开始合成，但可能拿到的 buffer 还没 ready
- 增大 sf offset → SF 等更久再开始，更大概率拿到 fresh buffer，但留给合成的时间窗口变短

这组参数没有普适最优值，需要结合具体设备的 GPU 性能、显示刷新率、典型应用场景做 trade-off。

---

## 7. 相关代码路径

以 Android 13 AOSP 为参考：

VSYNC 信号生成和分发的核心代码在以下位置，供需要深入源码的读者定位：

```
frameworks/native/services/surfaceflinger/Scheduler/
├── VSyncDispatch.h          // VSYNC 分发接口定义
├── VSyncDispatchTimerQueue.cpp  // 基于定时器的 VSYNC 分发实现
├── VSyncTracker.h           // HW_VSYNC 追踪和预测
├── Scheduler.cpp            // 调度策略，决定 app/sf/appsf 的偏移
└── EventThread.cpp          // 向应用和 SF 分发 VSYNC 事件
```

`Scheduler::calculate` 方法中可以看到 appsf 模式的切换逻辑——根据 `presentLatency` 和历史帧耗时决定是否将 app 调度到和 SF 同一个周期。

---

## 8. 总结

三个 VSYNC 信号解决的是同一个问题的不同层面：如何在固定刷新率的屏幕上，用最小延迟、最稳定的节奏把帧送到用户眼前。

- VSYNC-app 负责唤醒应用，是渲染管线的第一级
- VSYNC-sf 负责唤醒 SurfaceFlinger，是渲染管线的第二级
- VSYNC-appsf 是一种优化策略，在条件允许时把两级压缩为一级，降低端到端延迟

做性能分析时，关注三者的时间差和帧耗时的关系，就能判断延迟瓶颈在绘制侧还是合成侧，以及系统的 VSYNC 调度策略是否合理。
