# Android 13 AOSP 中 VSYNC-app、VSYNC-sf 与 `appSf` connection：作用、边界和 Perfetto 分析方法

> **适用范围**：本文以 AOSP `android-13.0.0_r6`（API 33）为基准，讨论 SurfaceFlinger、Choreographer 与 Perfetto FrameTimeline 中可验证的时序关系。厂商 ROM、不同 Android 版本、可变刷新率（VRR）及高刷新率设备可能改变轨道名称、deadline 和调度细节；遇到差异时，应以目标设备源码、trace 配置和同一帧的 token 关联为准。

## 目录

- [1. 先统一四个概念](#1-先统一四个概念)
- [2. Android 13 中的 app 与 appSf connection](#2-android-13-中的-app-与-appsf-connection)
- [3. 一帧从应用到显示器的典型路径](#3-一帧从应用到显示器的典型路径)
- [4. Phase、work duration 与 ready duration](#4-phasework-duration-与-ready-duration)
- [5. 用 FrameTimeline 建立同一帧的证据链](#5-用-frametimeline-建立同一帧的证据链)
- [6. 实战：区分未请求绘制、迟交付与 jank](#6-实战区分未请求绘制迟交付与-jank)
  - [6.1 先判断业务是否需要新画面](#61-先判断业务是否需要新画面)
  - [6.2 再判断应用是否按 deadline 交付](#62-再判断应用是否按-deadline-交付)
  - [6.3 判断是应用、SF 还是显示链路责任](#63-判断是应用sf-还是显示链路责任)
  - [6.4 BufferQueue、fence 与 latch 的辅助验证](#64-bufferqueuefence-与-latch-的辅助验证)
- [7. 常见误判与正确表述](#7-常见误判与正确表述)
- [8. Android 13 源码路径与采集建议](#8-android-13-源码路径与采集建议)
- [9. 总结](#9-总结)

---

## 1. 先统一四个概念

### 1.1 HW VSYNC、predicted VSYNC 与软件回调

显示硬件会提供与面板刷新相关的 VSYNC 时序；但应用和 SurfaceFlinger 实际收到的往往是基于预测模型分发的软件回调。AOSP 会根据显示状态、刷新率、present fence 等信息跟踪并预测后续 VSYNC，再在合适的时刻唤醒工作线程。

因此要区分：

| 名称 | 含义 | 不能直接推出的结论 |
|---|---|---|
| HW VSYNC | 显示硬件/Composer 相关的刷新时序样本 | 不代表每个应用线程都在此刻运行 |
| predicted VSYNC | Scheduler/VSyncTracker 预测的目标呈现时刻 | 不是应用真实开始执行 `doFrame` 的时间 |
| app VSYNC callback | 面向普通应用连接分发的回调 | 不代表每个刷新周期一定有一次应用绘制 |
| SF VSYNC callback | 面向 SurfaceFlinger 连接分发的回调 | 不等于 `composite` slice 起点或最终上屏时间 |

在固定 60 Hz、显示处于活动状态的理想场景中，周期通常接近 16.6 ms；但刷新率切换、VRR、idle、硬件 VSYNC 开关、预测校正和线程调度都会让 trace 上的事件与“每 16.6 ms 必有一个软件 slice”不同。**不要把某条 trace 轨道的间隔直接等同于硬件 VSYNC 的物理周期。**

### 1.2 `doFrame`、buffer 与 present 是不同阶段

- `Choreographer#doFrame`：应用线程开始处理该帧回调的观测点。
- `DrawFrame` / GPU work：RenderThread 与 GPU 生成 buffer 的过程。
- `queueBuffer`：生产者将某个 buffer 交给 BufferQueue 的时刻。
- `latchBuffer`：SurfaceFlinger 选取该 buffer 用于后续合成的时刻。
- `present`：HWC/Display HAL 和显示设备使结果在屏幕上呈现的过程。

这些事件可能属于不同线程、不同进程，甚至不同刷新周期。`doFrame` 开始、GPU 完成、SF 合成开始和最终呈现绝不能当作同一个时间点。

### 1.3 FrameTimeline 的 frame identity

FrameTimeline 用 token 将应用帧、SurfaceFlinger DisplayFrame 与 trace 中的工作关联起来。分析一帧时，应优先使用：

- `surface_frame_token`：应用/Layer 帧标识；
- `display_frame_token`：SurfaceFlinger DisplayFrame 标识；
- `vsyncId`：Choreographer、RenderThread、SF 消息路径中可用于辅助关联的 ID；
- Perfetto flow：从应用 Actual Timeline 到对应 SF Timeline 的关联线。

**同一帧的 token/flow 比“两个 slice 是否恰好落在同一个 16.6 ms 网格”可靠得多。**

---

## 2. Android 13 中的 app 与 appSf connection

### 2.1 可从 AOSP 源码确认的事实

在 Android 13 AOSP 中，SurfaceFlinger 初始化时会创建两条 EventThread/VSync connection：

```cpp
// frameworks/native/services/surfaceflinger/SurfaceFlinger.cpp
mAppConnectionHandle = mScheduler->createConnection("app", ...);
mSfConnectionHandle  = mScheduler->createConnection("appSf", ...);
```

当 framework 请求显示事件连接时：

```cpp
// SurfaceFlinger::createDisplayEventConnection
vsyncSource == eVsyncSourceSurfaceFlinger
        ? mSfConnectionHandle
        : mAppConnectionHandle;
```

框架侧对应两个 VSync source：

```java
DisplayEventReceiver.VSYNC_SOURCE_APP
DisplayEventReceiver.VSYNC_SOURCE_SURFACE_FLINGER
```

普通应用使用的是 `VSYNC_SOURCE_APP`；`Choreographer.getSfInstance()` 才会使用 `VSYNC_SOURCE_SURFACE_FLINGER`。

### 2.2 `appSf` 不等于“第三条低延迟 VSYNC 信号”

`appSf` 是 Android 13 SurfaceFlinger 源码中 **SF connection 的名称**。它不能单独证明存在一条“应用和 SF 共用相位”的独立硬件时钟，也不能仅凭 trace 出现 `appSf` 或两个 slice 位于同一周期，就推出系统切换到某个“appsf 低延迟模式”。

更稳妥的理解是：

- `app` connection：为应用侧显示事件连接提供时序；
- `appSf` connection：为 SurfaceFlinger source 提供时序；
- 二者都由同一个 VSync 调度/预测系统服务，但具有各自的 work/ready 时间要求；
- 应用工作与 SF 工作可能在时间上重叠，也可能跨显示周期；是否按时显示要由具体帧的 deadline、buffer、fence 和 present 结果决定。

> 如果某厂商 ROM 或其他 Android 版本确实实现了额外的低延迟调度策略，应以该版本的 `SurfaceFlinger.cpp`、`Scheduler`、`EventThread` 源码和 token/fence trace 为依据单独说明，不应把它泛化为 Android 13 AOSP 的 `appSf` 语义。

### 2.3 `Choreographer#doFrame` 与 SF `composite` 的正确关系

`doFrame` 是应用线程真正开始执行帧回调的时间，可能已经受到 Looper 排队、CPU 调度或主线程繁忙的影响；它不是 VSYNC 到达应用进程的无误差替代物。

同理，SF 的 `commit`、`composite`、HWC 调用和 present 分别是不同阶段。SF 的 VSync callback 先经过 MessageQueue/消息分发，再驱动提交与合成工作；**不能把 `composite` 的起始时刻定义为唯一的“VSYNC-sf 实际触发点”。**

![应用侧 doFrame、RenderThread、fence 与 SF 消费关系（概念示意）](trace-vsync-app-doframe对应关系.png)

---

## 3. 一帧从应用到显示器的典型路径

下面是固定刷新率下的一条**典型**路径，不是固定的“1 帧”或“2 帧”时延公式：

```text
业务状态变化 / 输入 / 动画
          │
          ▼
View.invalidate() / requestLayout() / Compose recomposition / FrameCallback
          │
          ▼
Choreographer#doFrame
  ├─ input / animation / traversal callbacks
  └─ View measure / layout / draw
          │
          ▼
RenderThread + GPU
          │
          ▼
queueBuffer ──► BufferQueue ──► SF latchBuffer
                                      │
                                      ▼
                           commit / composition / HWC present
                                      │
                                      ▼
                            Display HAL / panel scan-out
```

同一刷新周期内，应用可以处理一帧、SF 可以合成另一帧，GPU 还可以执行第三帧的工作。这种流水化提高吞吐量，但端到端延迟取决于目标呈现时刻、buffer 是否已经可用、GPU/HWC 工作时长以及 Display HAL 是否按时 present。

### 3.1 为什么不能只说“至少两个 HW VSYNC”

“应用在周期 N 画、SF 在周期 N+1 合成”的图可以帮助理解流水线，但不应作为普遍规则：

- 应用可能没有新的绘制请求；
- BufferQueue 可能已经有可消费 buffer；
- GPU fence 可能晚于预期；
- SF 可能走 device composition 或 GPU/client composition；
- HWC/Display HAL 的 present 可能跨目标周期；
- 刷新率和预测 present time 可能变化。

应使用 FrameTimeline 的 expected/actual slice、`present_type`、token/flow 与 fence 来量化具体帧，而不是从 `T_sf - T_app` 是否小于一个周期推导模式。

---

## 4. Phase、work duration 与 ready duration

### 4.1 VSyncDispatch 的调度模型

Android 13 的 `VSyncDispatch::ScheduleTiming` 包含：

- `workDuration`：客户端预计完成工作所需时长；
- `readyDuration`：客户端完成后仍需为下游链路预留的时间；
- `earliestVsync`：允许瞄准的最早 predicted VSYNC。

回调目标是让工作在目标呈现时刻之前完成，而不是简单的“在某个 HW VSYNC 后加一个固定 offset”。在 `VSyncDispatch.h` 中，回调语义是相对目标 predicted VSYNC 提前 `workDuration + readyDuration` 分发。

### 4.2 为什么不要直接按 offset 大小调优

不同版本和厂商实现对 phase/offset 的符号、基准和阈值可能不同。Android 13 的 `VsyncConfiguration.cpp` 还会根据刷新率选择不同配置，并处理面向下一次或下下次 VSYNC 的情况。

因此：

- 不要把“offset 数值变小 = 一定更早唤醒”当作跨设备规律；
- 不要直接在生产设备上靠调 phase 解决应用 jank；
- 调整时必须同时验证 app work window、SF/HWC work window、功耗、输入延迟和 deadline miss；
- 对应用开发者而言，优先优化主线程、RenderThread、GPU 和 BufferQueue 阻塞，通常比改系统 phase 更安全。

---

## 5. 用 FrameTimeline 建立同一帧的证据链

FrameTimeline 从 Android 12 起可用于识别 jank。它的价值不在于“看颜色”，而在于把 deadline、完成时间、责任侧和帧关联放在同一条证据链上。

### 5.1 Expected Timeline 与 Actual Timeline

| 轨道 | 含义 |
|---|---|
| Expected Timeline | 调度器为该帧分配的预期完成窗口 |
| App Actual Timeline | 应用实际完成到提交给 SF 的时间范围；其结束与 GPU/post 完成有关 |
| SF Expected/Actual Timeline | SF 完成合成并更新到屏幕的预期与实际范围 |

实际 trace 中可从应用 Actual Timeline 选择某个 slice，再观察 Perfetto 绘制出的 flow 关联到对应 SurfaceFlinger Timeline；反向选择 DisplayFrame 可看到被合成的多个 layer frame。

### 5.2 颜色是辅助信息，不是最终判定

Android 13 AOSP 自带的 Perfetto FrameTimeline 文档给出的典型颜色语义如下；Perfetto UI 版本和 trace 数据源变化时应以当前 UI 为准：

| 颜色 | 典型含义 |
|---|---|
| 绿色 | good frame，无 jank |
| 浅绿色 | 高延迟状态：帧率可能平滑，但呈现偏晚、输入延迟增加 |
| 红色 | 该 slice 所属进程是 jank 原因 |
| 黄色 | 仅用于应用 slice：该帧 jank，但责任在 SurfaceFlinger |
| 蓝色 | dropped frame；不等同于 jank，例如 SF 选择更新帧而放弃旧帧 |

`Buffer Stuffing` 是 Jank Type/状态：应用在前一帧尚未呈现时持续向队列投递新帧，可能导致画面依旧平滑却增加输入延迟。它不应简单解释为“黄色帧被救回”。

![FrameTimeline：颜色只用于初筛，最终应结合 Jank Type 与帧详情（示意图）](trace-frametimeline红色丢帧和janktype.png)

> 上图是概念示意，不代表所有 Perfetto 版本的颜色映射。实际分析时请点击 slice 查看 `Present Type`、`On time finish`、`Jank Type`、`Prediction type`、`Layer Name` 和 `Is Buffer?`。

### 5.3 关键字段和判断顺序

1. 用目标应用、Layer Name、`surface_frame_token` 找到需要分析的帧。
2. 查看 `On time finish`：应用是否按该帧 deadline 完成。
3. 查看 `Present Type`：呈现是 early、on-time 还是 late。
4. 查看 `Jank Type`：区分 `AppDeadlineMissed`、`BufferStuffing`、`SurfaceFlingerCpuDeadlineMissed`、`SurfaceFlingerGpuDeadlineMissed`、`DisplayHAL`、`PredictionError` 等。
5. 通过 flow 和 `display_frame_token` 关联到 SF DisplayFrame。
6. 最后回看应用主线程、RenderThread/GPU、BufferQueue、SF/HWC 轨道验证原因。

这样得到的是“同一帧”的因果链，而非多个时间上接近的 slice 的猜测。

---

## 6. 实战：区分未请求绘制、迟交付与 jank

### 6.1 先判断业务是否需要新画面

屏幕在多个刷新周期内没有变化，**不等于丢帧**。页面静止、动画结束、数据没有变化、窗口没有变化时，应用没有必要请求新的 traversal 或提交新的 buffer。

应先记录或在 trace 中确认是否有以下业务触发：

- 输入反馈、滚动、动画帧推进；
- 网络/数据库结果导致的 UI 状态变化；
- `invalidate()`、`requestLayout()`、`Choreographer.postFrameCallback()`；
- Compose state 变更及 recomposition；
- Surface/窗口尺寸、可见性或 transaction 变化。

![应用没有新的绘制请求时的 Perfetto 轨道示意](trace-app未请求绘制正常静止.png)

下表给出实用区分：

| 检查点 | 未请求绘制（正常静止） | 已请求绘制但未按时交付 |
|---|---|---|
| 业务事件 | 没有需要刷新 UI 的事件 | 动画、滚动、输入反馈或数据变化要求刷新 |
| Choreographer | 没有新的有效绘制工作，或 callback 不涉及 traversal | 有对应 `doFrame`，但执行/排队过久 |
| 主线程/RenderThread | 无 `performTraversals`、draw、`DrawFrame` 链路 | 有绘制链路，且可能跨 deadline |
| BufferQueue | 无新的 `queueBuffer` | 新 buffer 较晚入队或仍不可用 |
| FrameTimeline | 没有需要分析的新应用 frame | 对应 frame 有 late present 或具体 Jank Type |

### 6.2 再判断应用是否按 deadline 交付

#### 首选：FrameTimeline

对于 Android 12+，优先分析 Actual Timeline 的 `On time finish` 与 `Jank Type`。这是比相邻 `doFrame` 间隔更接近“最终显示结果”的证据。

#### 辅助：`doFrame`、主线程和 RenderThread

相邻 `doFrame` 起点间隔在固定 60 Hz、持续动画等前提下可用于快速筛查：明显大于一个周期时，说明应用回调节奏出现异常。但以下情况都会使该方法失效或产生误判：

- 页面本来没有请求下一帧；
- 刷新率发生切换或应用被 frame-rate override；
- callback 被合并、排队，或主线程调度延迟；
- 只看到了 `doFrame`，却没有关联到具体 Layer/buffer；
- SF/Display HAL 才是 late present 的责任方。

因此不要使用 `round(ΔT / VSYNC 周期) - 1` 作为“确认丢帧”的通用公式。它最多是一个**固定刷新率下的经验估算**，必须用 FrameTimeline、queue/latch/present 证据复核。

![持续有绘制需求时 doFrame 间隔异常的概念示意](trace-doframe帧间隔异常丢帧.png)

### 6.3 判断是应用、SF 还是显示链路责任

| 观察结果 | 优先结论 | 下一步验证 |
|---|---|---|
| `AppDeadlineMissed` / 应用 `On time finish = false` | 应用侧 deadline miss | `doFrame`、主线程 runnable、RenderThread、GPU/post 时间 |
| `BufferStuffing` / late present 但应用完成及时 | 队列积压和延迟，不要直接归类为“卡顿丢帧” | queue/dequeue、buffer 数量、输入延迟 |
| `SurfaceFlingerCpuDeadlineMissed` | SF 主线程/合成工作过晚 | commit、composition、transaction、HWC validate/present |
| `SurfaceFlingerGpuDeadlineMissed` | SF GPU 合成路径过晚 | client composition、SF GPU fence |
| `DisplayHAL` | SF 下发及时但 HAL/显示侧晚呈现 | present fence、HWC/Display HAL、设备实现 |
| `PredictionError` | 预测与实际硬件时序偏离 | 刷新率/模式变化、VSyncTracker、是否偶发 |

“SF 本周期没有更新某个 layer”只是一个现象：可能是应用没有请求绘制、应用晚交付、SF 选择更新 buffer，或该 layer 本就不需要变化。必须先确认业务应有新帧，再追踪同一 frame 的 token 和 fence。

### 6.4 BufferQueue、fence 与 latch 的辅助验证

#### 没有新的 latch，不自动等于丢帧

仅当已确认业务需要更新、且存在对应的 frame request / `doFrame` / FrameTimeline frame 时，目标 Layer 在预期周期没有新 buffer 被 latch 才是进一步排查的强信号。

![BufferQueue / Layer 更新与复用旧 buffer 的概念示意](trace-buffertx-layer-latch判断丢帧.png)

#### Fence 必须与同一个 buffer 对应

`DrawFrame` 结束不代表 GPU 已完成，但“某个 GPU fence 晚于某个 VSYNC-sf”本身也不足以下结论。分析时应确认：

1. fence 是否属于目标 Layer 的目标 buffer；
2. buffer 是否已经 `queueBuffer`；
3. SF 是否尝试 acquire/latch；
4. 当前目标 present deadline 是什么；
5. FrameTimeline 对最终 frame 给出的 Jank Type 是什么。

![GPU completion fence 与 SF deadline 的关系（概念示意）](trace-gpu-fence晚于vsync-sf判断丢帧.png)

### 6.5 一条可执行的定位流程

```text
用户观察到画面不更新 / 操作延迟
        │
        ├─ 业务是否应当产生新画面？
        │      └─ 否 → 正常静止；不要以“没有 queueBuffer”判定丢帧
        │
        └─ 是
            │
            ├─ 是否有对应 FrameTimeline frame？
            │      ├─ 有 → 看 On time finish、Present Type、Jank Type、token/flow
            │      └─ 没有 → 查 frame request、Choreographer、窗口/Layer 可见性和 trace 配置
            │
            ├─ 应用是否按 deadline 完成？
            │      ├─ 否 → 主线程 / RenderThread / GPU / queueBuffer 链路
            │      └─ 是 → SF / HWC / Display HAL / buffer stuffing 链路
            │
            └─ 使用目标 frame 的 buffer、fence、latch 和 present 事件闭合证据链
```

---

## 7. 常见误判与正确表述

| 容易误判的说法 | 更准确的说法 |
|---|---|
| “`composite` 开始就是 VSYNC-sf 到达。” | SF VSync callback、消息分发、commit、composition 和 present 是不同阶段；需用 token/消息路径关联。 |
| “`doFrame` 起点就是 VSYNC-app 触发点。” | 它是应用线程开始执行的观测点，可能晚于回调到达。 |
| “相邻 doFrame 33 ms 就确认丢 1 帧。” | 仅是持续绘制下的筛查线索；仍需确认是否有绘制需求及最终呈现结果。 |
| “没有新 buffer 被 latch 就是 SF 丢帧。” | 静态 layer 也会复用旧 buffer；先确认业务应有新帧。 |
| “GPU fence 晚于下一次 SF VSync 就一定丢帧。” | 要确认 fence、buffer、latch 和目标 deadline 属于同一帧。 |
| “所有卡顿下 VSYNC 都固定 16.6 ms。” | 固定 60 Hz 是示例；VRR、刷新率切换、预测/硬件 VSYNC 状态会改变可观测轨道。 |
| “蓝色 dropped frame 等于 jank。” | dropped frame 与 jank 不是同义词；请结合 Jank Type 和 Present Type。 |

---

## 8. Android 13 源码路径与采集建议

### 8.1 关键源码路径

```text
frameworks/native/services/surfaceflinger/SurfaceFlinger.cpp
  - 创建 app / appSf connection
  - 根据 VsyncSource 选择连接

frameworks/native/services/surfaceflinger/Scheduler/VSyncDispatch.h
  - ScheduleTiming：workDuration、readyDuration、earliestVsync

frameworks/native/services/surfaceflinger/Scheduler/VSyncDispatchTimerQueue.cpp
  - 基于预测 VSYNC 的 callback 调度

frameworks/native/services/surfaceflinger/Scheduler/VsyncConfiguration.cpp
  - app/SF 配置、不同刷新率下的 phase/work duration

frameworks/native/services/surfaceflinger/Scheduler/MessageQueue.cpp
  - SF VSync callback、FrameTimeline token 与 frame dispatch

frameworks/native/services/surfaceflinger/Scheduler/EventThread.cpp
  - 向客户端分发显示事件

frameworks/base/core/java/android/view/Choreographer.java
  - 应用侧 VSync source、doFrame、jitterNanos、skipped-frame 处理

external/perfetto/docs/data-sources/frametimeline.md
  - Expected/Actual Timeline、颜色、Jank Type、flow、SQL 表
```

### 8.2 推荐采集内容

分析前至少确认 trace 包含：

- `android.surfaceflinger.frametimeline` 数据源；
- SurfaceFlinger、view、gfx、sched 等 atrace 类别；
- 应用主线程和 RenderThread；
- SurfaceFlinger/HWC 相关轨道；
- 需要时加入 GPU、fence、BufferQueue 与显示模式/刷新率信息。

仓库中的 `.perfetto-trace` 文件仅是实际采集样本。使用它们作为文章证据前，建议在同目录补充采集设备、Android build、刷新率、复现场景、trace config 和脱敏说明；缺少这些元数据的 trace 不应单独支撑跨设备结论。

### 8.3 可选 SQL 起点

Perfetto SQL 中可从以下表开始：

```sql
SELECT
  ts, dur, surface_frame_token, display_frame_token,
  jank_type, on_time_finish, present_type, layer_name
FROM actual_frame_timeline_slice;
```

再与 `expected_frame_timeline_slice` 按 token 和进程信息关联，建立应用帧到 SF DisplayFrame 的映射。字段名称和可用性取决于 trace/Perfetto 版本，执行前应使用当前 trace processor 的 schema 确认。

---

## 9. 总结

- Android 13 AOSP 中可明确识别 `app` 与 `appSf` 两个 VSync connection；`appSf` 是 SurfaceFlinger connection 的名称，不能直接当成“第三条应用与 SF 共用相位的 VSYNC 信号”。
- 一帧的正确分析顺序是：**业务是否要求更新 → FrameTimeline token/flow → deadline 与 Jank Type → 应用、GPU、BufferQueue、SF/HWC/Display HAL 的同帧证据**。
- `doFrame` 间隔、没有 latch、fence 时间和颜色都很有价值，但都是辅助线索；只有同一帧的 token、buffer、fence、latch 和 present 能形成可靠结论。
- 相位、刷新率和调度策略具有版本与设备差异；应避免用“永远”“必然”“固定两帧”等绝对结论描述真实显示系统。

## 参考资料

1. AOSP Android 13 r6：`frameworks/native/services/surfaceflinger/` 与 `frameworks/base/core/java/android/view/Choreographer.java`
2. AOSP Perfetto：`external/perfetto/docs/data-sources/frametimeline.md`
3. [Android graphics and VSYNC implementation guidance](https://source.android.com/docs/core/graphics/implement-vsync)
4. [Perfetto FrameTimeline documentation](https://perfetto.dev/docs/data-sources/frametimeline)
