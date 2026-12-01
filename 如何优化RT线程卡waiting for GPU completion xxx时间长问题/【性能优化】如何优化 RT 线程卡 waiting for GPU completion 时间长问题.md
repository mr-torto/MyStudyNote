# 【性能优化】RT 等 GPU 太久怎么优化？基于 Android 11 的源码与定位方法

滑动掉帧时，trace 里一边是 RenderThread 的 `queueBuffer` 长耗时，一边是 `waiting for GPU completion N`，问题该从哪里下手？很多人第一反应是“RT 线程卡在 `waiting for GPU completion` 了”，但它们其实分属不同线程。先确认各自在等什么，再用单变量效果开关实验，把异常收敛到具体组件和绘制方式，才能避免盲改。本文从 AOSP 源码解释这条链路，再系统讨论如何降低绘制成本、验证优化收益。

> **30 秒速览（核心结论）**
> - **`waiting for GPU completion N` 不是 RT 线程本身阻塞**：它是 `Surface.cpp` 中独立静态监测线程 `FenceMonitor` 的等待区间，`N` 是监测器编号而非耗时或帧号。
> - **RT 的 `queueBuffer()` 变长，往往是在等上一笔 GPU 工作**：EGL 生产者受 `BufferQueueProducer` 节流，当前帧提交时会等待上一笔 `acquireFence` signal。
> - **App 侧与 SF 侧的 `GPU completion` 归属不同**：前者通常观察 App 渲染 buffer，后者通常关联 SF 自己的 CLIENT（GPU）合成输出；分析前必须先看进程、线程、Surface / layer 和提交时序。
> - **落地定位靠可控实验**：固定设备条件后做单变量效果开关 + A/B/A 复测，用 trace 长尾、`gfxinfo` 与目标 layer 呈现共同验收。

**版本基线：Android 11 / API 30，源码固定为 `android-11.0.0_r1`。** 这里指设备运行的系统版本，不是 App 的 `targetSdkVersion`。正文以硬件加速的普通 View 和 HWUI Skia OpenGL 管线为主；Vulkan、独立 Surface 与厂商修改涉及的差异会单独说明。

前文 [《主线程掉帧一眼定位，RenderThread 卡顿为啥总是没头绪？》](../主线程掉帧一眼定位，RenderThread%20卡顿为啥总是没头绪？/【性能优化】主线程掉帧一眼定位，RenderThread卡顿为啥总是没头绪-公众号版.md) 讨论过渲染链路。本文先把几个最容易带偏定位方向的边界讲清楚。

## 一、这段等待是谁打出来的，能证明什么

### 1.1 `GPU completion` 是监测线程，末尾数字是编号

Android 11 的 [Surface.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/libs/gui/Surface.cpp) 在开启 graphics trace 时，用 `FenceMonitor` 观察尚未完成的 fence。fence 是一个同步对象，用来表达某项异步工作是否已经完成。

关注下面两个位置：`Surface::queueBuffer()` 把随 buffer 提交的 fence 交给监测器；监测器自己的线程负责等待。以下为源码节选，省略了队列维护、条件变量和错误处理。

```cpp
// Surface::queueBuffer() 末尾
if (CC_UNLIKELY(atrace_is_tag_enabled(ATRACE_TAG_GRAPHICS))) {
    static FenceMonitor gpuCompletionThread("GPU completion");
    gpuCompletionThread.queueFence(fence);
}

// FenceMonitor::threadLoop() 中
snprintf(message, sizeof(message), "waiting for %s %u", mName, fenceNum);
ATRACE_NAME(message);
status_t result = fence->waitForever(message);
```

因此，`waiting for GPU completion 121` 中的 `121` 是监测器编号，耗时要看 slice 的 duration。这个编号不能直接当作 BufferQueue 的 frame number；`FenceMonitor` 也是进程内的静态监测器，同一进程的多个 Surface 可能共用它。

**这段 slice 记录的是监测线程观察 fence 完成的等待区间**，既不表示 RenderThread 在同一位置阻塞，也不等于某一帧的纯 GPU 执行时间：

- GPU 工作在监测开始前可能已经提交，甚至执行了一部分。
- 监测队列按顺序处理，前面的 fence 会影响后面 fence 的观察时机。
- 等待结束的打点受监测线程唤醒与 CPU 调度影响。
- GPU 完成前可能存在任务排队、输入依赖和其他进程争用。

> **边界提醒：** 已经完成的 fence 在入队时会走 `GPU completion fence N has signaled` 分支，不会产生同样的长等待片段，因此不能只统计 `waiting` slice 就当成全部渲染帧。

下面保留一张真机轨道识别示例，重点观察 RenderThread 与 `GPU completion` 分属两条线程轨道：

![RenderThread 与 GPU completion 分属不同轨道](images/trace-app-gpu-completion-tracks.png)

*图 1：截图包含 Expected / Actual Timeline，属于 Android 12+ 的 FrameTimeline 能力或移植实现，不能作为原生 API 30 的界面与机制证据。这里仅用于辨认线程位置；设备版本和根因需要原始 trace 进一步确认。*

### 1.2 RT 真正卡住时，要看等待所在的调用链

两条轨道同一时刻出现长等待，只说明需要继续查关联。Android 11 上至少要区分以下三种情况：

| 观察位置 | 可能在等待什么 | 下一步查什么 |
|---|---|---|
| `GPU completion` 线程 | 已提交 buffer 对应 fence 的完成 | 所属进程、提交位置、监测队列、对应操作阶段 |
| RT 的 `dequeueBuffer` 或驱动取 buffer 路径 | 可用槽位、分配、消费者释放，以及复用 buffer 前的同步依赖 | BufferQueue 状态、消费者处理速度、release fence、驱动调用栈 |
| RT 的 `queueBuffer` / `eglSwapBuffers` | 生产节流、Binder、锁、回调或驱动内部同步 | 展开子 slice，核实具体等待点和 fence 来源 |

其中有一条可以直接从源码确认：[BufferQueueProducer::queueBuffer()](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/libs/gui/BufferQueueProducer.cpp) 会对 EGL 生产者执行节流——保存当前 fence，并等待**上一笔**提交的 fence。下面是同一函数内的相关节选：

```cpp
lastQueuedFence = std::move(mLastQueueBufferFence);
mLastQueueBufferFence = std::move(acquireFence);

// 原函数在离开锁作用域后执行等待；省略中间的状态更新。
if (connectedApi == NATIVE_WINDOW_API_EGL) {
    lastQueuedFence->waitForever("Throttling EGL Production");
}
```

这解释了为什么**当前帧的 `queueBuffer()` 变长，往往是上一笔 GPU 工作还没完成**，也解释了为什么 trace 中 RT 的 `queueBuffer -> waitForever` 常与上一笔 `waiting for GPU completion` 几乎同时结束。整个跨线程时序关系如下图所示：

![Android 11 EGL 生产节流与 FenceMonitor 跨线程时序示意图](images/fig-rt-fence-timeline.png)

*图 2：基于 `android-11.0.0_r1` 源码逻辑绘制的跨线程时序示意图（非实测耗时）。Frame N 在 `queueBuffer()` 中触发 EGL 节流并等待 Frame N-1 的 `acquireFence`，待 GPU 渲染完成并 signal 后，RT 与监测线程同步唤醒。*

在 BufferQueueProducer 位于其他进程时，App 侧还可能体现为 Binder 等待，需要沿事务继续追。`Throttling EGL Production` 是传给 `waitForever()` 的日志标识，不一定原样显示成 trace slice；[Fence.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/libs/ui/Fence.cpp) 中直接打出的函数名是 `waitForever`。这条分支要求 `NATIVE_WINDOW_API_EGL`，分析 Vulkan 时应另查其提交与同步路径。

另一类常见等待发生在 `dequeueBuffer()`：`waitForFreeSlotThenRelock()` 可能因没有可用槽位而等待；拿到槽位后，还需遵守消费者返回的释放依赖，避免覆盖仍被读取的 buffer。长耗时可能来自下游积压、显示节奏或分配成本，不能仅凭函数名判断 App 的着色任务过重。

下面是一张包含 `queueBuffer -> waitForever` 与相邻帧 `dequeueBuffer` 的真机 trace 轨道形态示例：

![RenderThread 中 queueBuffer 与 dequeueBuffer 及 GPU/HWC 监测轨道示例](images/trace-rt-dequeue-queue-buffer.png)

*图 3：真机 Perfetto 轨道形态示例，展示了 RenderThread 内 `eglSwapBuffers` → `queueBuffer` → `waitForever` 与相邻帧 `dequeueBuffer`，以及上方 `GPU` / `HWC` 监测轨道的并列关系。截图包含 `BufferTX` / `VRI` 等更高系统版本的命名，仅用于演示调用栈与轨道识别，不作为原生 Android 11 接口证据。*

### 1.3 SF 接收新 buffer 与 SF 自己的 GPU 合成要分开

SurfaceFlinger（SF）负责接收各窗口的 buffer，组织图层合成，再交给显示链路。先分清三种 fence 各自回答的问题：

- **acquire fence**：App 提交，表达“这个输入 buffer 何时可以安全读取”。
- **release fence**：消费者返回，表达“何时不再使用这个 buffer、可以安全复用”。
- **present fence**：跟踪屏幕显示呈现时机。

在 Android 11 的普通 BufferQueueLayer 路径中，[BufferLayer::latchBuffer()](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/BufferLayer.cpp) 会检查 `fenceHasSignaled()`。若当前不满足接收条件，它记录 `!fenceHasSignaled()`，请求后续更新并直接返回。这表示该 layer 本次没有接收新 buffer，可能继续使用旧内容，不能直接描述成“整个 SF 阻塞等待 App”或“整个屏幕停止合成”。

> **边界提醒：** [BufferQueueLayer::fenceHasSignaled()](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/BufferQueueLayer.cpp) 对可丢弃 buffer 有例外，并受 `debug.sf.latch_unsignaled` 影响（原生基线默认值为 `0`，厂商版本和其他 layer 路径需另查）。`fence unsignaled` 可作现象描述，本分支精确打点是 `!fenceHasSignaled()`。

另一种完全不同的情况发生在 **SF 自己使用 GPU 合成（CLIENT 合成）** 时。Android 11 的 [Output.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/CompositionEngine/src/Output.cpp) 通过 RenderEngine 绘制 client target（交给显示合成器的 GPU 合成结果），[RenderSurface.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/CompositionEngine/src/RenderSurface.cpp) 随后把结果 buffer 和完成 fence 排入输出队列，同样会触发 `Surface.cpp` 中的 GPU completion 监测。

两条路径的归属与排查方向对照如下：

![App 侧与 SurfaceFlinger 侧 GPU completion 归属对照图](images/fig-app-vs-sf-gpu-completion.png)

*图 4：App 进程与 SurfaceFlinger 进程中的 `GPU completion` 监测路径及归属对照。注意 SF 输出完成同样可能依赖输入 buffer 与 GPU 排队，不能把它的等待全算成 SF 自身的着色开销。*

分析前至少记录 **进程、线程、Surface / layer、提交时序** 四要素，再判断该优化 App 绘制还是合成路径。

## 二、`Canvas.drawXxx()` 为什么不能直接对应等待时间

### 2.1 `flush commands` 是 CPU 侧提交区间

在 API 30 的硬件加速 View 路径中，主线程通常把绘制操作录制进 RenderNode 的 DisplayList，RenderThread 再重放这些操作。DisplayList 是可复用的绘制指令记录，本身不等于一张已经画好的图片。

下图概括了从主线程录制到 GPU 异步执行与显示呈现的简化链路（不表示各阶段严格串行，也不要求每帧都重新录制所有 View）：

![Android 11 HWUI Skia OpenGL 渲染链路与关键 Trace 打点边界](images/fig-canvas-to-gpu-pipeline.png)

*图 5：Android 11 HWUI Skia OpenGL 渲染链路与关键打点边界示意，对应源码入口包括 [SkiaRecordingCanvas.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/pipeline/skia/SkiaRecordingCanvas.cpp)、[SkiaPipeline.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/pipeline/skia/SkiaPipeline.cpp) 和 [SkiaOpenGLPipeline.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/pipeline/skia/SkiaOpenGLPipeline.cpp)。*

在 `SkiaPipeline::renderFrame()` 末尾，关键打点对应下面的调用（源码节选）：

```cpp
ATRACE_NAME("flush commands");
surface->getCanvas()->flush();
```

这段 duration 记录的是 **CPU 在该作用域里消耗的墙钟时间**。GPU 异步执行不代表 `flush()` 一定迅速返回——资源准备、驱动提交以及内部同步都可能带来成本；反过来，`flush commands` 很短也不能证明 GPU 很快。

### 2.2 用 API 建立候选方向，再通过实验验证

下面按 API 30 可用的 Canvas 操作归类。表中的 GPU 工作是候选路径，具体实现仍受 Paint、裁剪状态、Skia 优化和驱动影响。

| 应用层操作 | 候选工作与成本 | 定位时优先改变的变量 |
|---|---|---|
| `drawRect()`、`drawRoundRect()`、`drawCircle()` | 几何覆盖、抗锯齿、着色与混合 | 可见面积、数量、透明度、Shader |
| `drawPath()`、`drawLines()` | 几何处理、覆盖计算；部分准备工作发生在 CPU | 节点数、轮廓是否每帧变化、描边和 PathEffect |
| `drawBitmap()` | 纹理准备或复用、采样、缩放、混合 | 解码尺寸、首次出现、是否每帧修改像素 |
| `drawText()` | CPU 文本处理、字形缓存及栅格化，GPU 采样与混合等 | 新字形、字号变化、阴影、大量动态文本 |
| `clipRect()`、`clipPath()` | 裁剪状态、几何裁剪、模板或覆盖处理 | 裁剪范围、轮廓复杂度、是否动态变化 |
| `saveLayer()`、`saveLayerAlpha()` | 隔离一组绘制并在恢复时合成，可能需要中间渲染目标 | layer 面积、嵌套深度、混合语义 |
| 渐变、BitmapShader | 每像素着色或纹理采样 | 覆盖面积、采样与混合复杂度 |
| `setShadowLayer()` 或 View 高程阴影 | 不同的阴影生成与绘制路径 | 阴影范围、轮廓、数量、动画变化 |

> **API 与打点边界提醒：**
> - Java `android.graphics.Canvas` 在 API 30 中用 `drawBitmap()` 绘制位图；Skia 内部的 `drawImage` / `drawImageRect` 不能直接写成 Java Canvas API。
> - `RenderEffect` 和 `View.setRenderEffect()` 从 API 31 才提供，不属于本文可直接使用的方案（[RenderEffect API 参考](https://developer.android.com/reference/android/graphics/RenderEffect)）。
> - 一条 Canvas 操作可能引出多个底层步骤，多个操作也可能被合并、裁剪或跳过。`clipPath()` 不保证离屏；`saveLayer()` 不保证每帧重新分配显存；DisplayList 不重录也不代表 GPU 不再绘制，不要用 Java API 调用次数推算最终 GPU 命令数。
> - 给 `onDraw()` 加 `Trace.beginSection()` 可定位主线程录制成本，但不能自动标记 GPU 执行区间；若需分析单个 GPU pass，需使用设备支持的 GPU profiler 或驱动计数器，并核实其是否覆盖目标进程和图形 API。

## 三、从等待现象收敛到具体效果

### 3.1 先建立同一操作的基线

先确认卡顿发生在哪个页面、哪一步操作，再同时展开主线程、RenderThread、GPU completion、SF 和 CPU 调度轨道。采集时打开 graphics / view 等相关 trace 类别；缺少打点时先排查采集配置和设备实现。

> **Android 11 版本提醒：** API 30 可以用系统跟踪或 Perfetto 查看 atrace / ftrace 数据，但**原生 Android 11 没有 Android 12 引入的 FrameTimeline Expected / Actual Timeline**，因此不能要求 API 30 设备提供该轨道的 jank 分类（[Perfetto FrameTimeline 文档](https://perfetto.dev/docs/data-sources/frametimeline)）。

分析一段异常时，按以下四步记录证据：

1. **找 RT 的具体长区间**：展开 `eglSwapBuffers`、`queueBuffer`、`dequeueBuffer` 的子调用，并确认线程状态是运行、可运行（Runnable）还是休眠等待；CPU 调度迟延需要单独处理。
2. **找相邻提交与 fence**：结合 `Trace GPU completion fence N`、监测线程和 BufferQueue 事件建立时序；不要把两条轨道上位置相近的 slice 强行当成同一帧。
3. **看消费者是否及时推进**：检查 layer 是否错过接收新 buffer 的机会（`!fenceHasSignaled()`）、SF 合成是否变长，以及 buffer 是否及时释放。
4. **检查系统条件**：记录刷新率、温度、功耗模式、后台负载和可用的 GPU 频率数据。同样的页面成本，在降频或 GPU 争用时表现会明显不同。

这一步的产出应是明确的候选判断——例如“EGL 生产节流被前一笔 fence 拖长”或“消费者迟迟不释放 buffer”——而不只是“看到 GPU waiting”。

### 3.2 按类别开关，再拆到组件与属性

确认应用绘制成本值得排查后，按页面实际使用的效果建立候选清单：模糊、阴影、半透明、重复背景、图片、自定义绘制、动画、独立 Surface 混排。优先测试**覆盖面积大、持续变化且容易隔离**的效果；这个顺序是按实验成本安排，不是通用收益排名。

下面的闭环流程要求保留原页面尺寸和操作节奏，尽量一次只改变一个因素：

![RT 等 GPU 异常单变量收敛与 A/B/A 验证闭环](images/fig-locate-methodology-v2.png)

*图 6：单变量效果开关收敛与 A/B/A 复测闭环流程。先核实归属与基线，再按效果类别与页面子模块逐级下钻，并通过恢复复测验证因果可重复性。*

“关闭效果后变快”只说明这项改动值得继续研究，它可能同时改变了离屏范围、图片尺寸、布局面积甚至 HWC 合成策略，不能把收益全部归因于某一个 Shader。

定位时优先**保留布局占位，用同尺寸内容替换效果**。`GONE` 会改变布局；清空视频覆盖层可能改变独立图层的合成方式；关闭图片可能连解码和上传一起消除。这些实验仍有参考价值，但记录中必须写明同时改变了哪些因素。

下面是三个待验证的实验设计（**不包含实测结论**）：

| 场景 | 单变量实验 | 要验证的证据 | 还需排除的变化 |
|---|---|---|---|
| Feed 快速滑动 | 保持图片尺寸和布局，单独关闭圆角或阴影 | RT 等待、上传阶段和帧间隔是否改善 | 图片缓存、裁剪实现是否同时改变 |
| 弹窗动画 | 用同区域静态模糊结果替换实时模糊 | 动画期间的提交与等待长尾是否下降 | 截图、读回、CPU 模糊是否被移到打开瞬间 |
| 视频控制层滑出 | 缩小遮罩区域，保留控制行为 | SF 合成类型、合成等待和视频呈现是否变化 | App 窗口与视频 Surface 是否仍按相同方式组合 |

找到方向后，再二分顶部区域、列表 item、弹窗或视频控制层，最后下钻到图片尺寸、裁剪方式、阴影范围等具体属性。恢复原属性复测，若问题稳定回现，因果证据才更充分。

### 3.3 用 A/B/A 记录代替一次性的“感觉变快”

A 是基线，B 是改动，最后恢复 A，用来排除温度、缓存或后台负载波动带来的假收益。冷缓存与热缓存分别测试，各组重复相同操作并保留原始 trace。下面是可直接复用的记录模板（所有指标均需实测填写）：

| 组别 | 改动 | RT queue/dequeue P95（ms） | GPU completion 等待 P95（ms） | 目标 layer 呈现间隔 / 长间隔比例 | 判断 |
|---|---|---|---|---|---|
| A0 | 原始效果 | 待测 | 待测 | 待测 | 建立基线 |
| B1 | 单独替换实时模糊 | 待测 | 待测 | 待测 | 记录其他路径变化 |
| A1 | 恢复原效果 | 待测 | 待测 | 待测 | 检查可重复性 |
| B2 | 降采样缓存方案 | 待测 | 待测 | 待测 | 同时检查画质与内存 |

> **口径提醒：** 监测线程等待的 P95 只是同口径辅助指标，需同时记录 slice 数量、监测队列和采集缺失情况，不能当作 GPU 帧耗时 P95；不同进程、不同 fence 类型也不要混算。

## 四、确认绘制成本后，分别怎么优化

下面按成本来源展开八类高频场景。每项优化都要同时回答两个问题：**“减少了什么工作”**和**“增加了什么代价”**。

### 4.1 模糊：先确认实现，再决定缓存与降采样

API 30 没有通用的 `View.setRenderEffect()` 模糊接口。项目中的毛玻璃可能来自 CPU 位图处理、RenderScript、自定义 OpenGL 或厂商能力；必须先确认实现，不能把所有模糊都归到 HWUI GPU。

对静态弹窗背景，可以在合适时机捕获一次，降采样后处理，再在动画期间复用。若底图每一维缩小为原来的四分之一，处理像素数约为原来的十六分之一，但实际收益还取决于算法与传输成本；模糊半径也要按缩放比例同步调整，避免放大后视觉失真。

落地时注意四个关键边界：

- **作用区域**：只处理实际显示模糊的范围，并为采样核保留足够边缘。若设计要求全屏后景模糊，就不能只截弹窗下方一小块。
- **捕获方式**：普通 View 绘制不自动包含独立 SurfaceView 内容；涉及视频或相机画面时，需核实 PixelCopy、源端取帧等方案的能力与权限限制。
- **工作线程**：不在 `onDraw()` 中同步截图、等待 GPU 读回、创建大图和执行模糊，也不在后台线程直接绘制活动 View 树；应按捕获接口要求取图，再把可独立执行的位图处理移到工作线程。
- **缓存失效**：尺寸、主题、底图或内容版本变化时及时更新缓存，避免“缓存”变成内容冻结。

滚动期间使用静态结果或降低更新频率、停止后再更新，是 API 30 可落地的产品策略。验收时务必检查等待是否被转移到了弹窗出现的第一帧，而不是只看后续动画变快。

### 4.2 阴影与圆角：比较具体实现，保留绘制边界

View 高程阴影、`Paint.setShadowLayer()` 和预渲染阴影图不是同一条路径。`elevation` 表达高程，不是直接设置模糊半径；列表阴影也可能存在缓存与复用，不应假定每个 item 每帧都重新生成完整阴影。

先分别测试阴影数量、覆盖范围、动态轮廓和圆角实现。静态形状可以对比 `.9.png` 阴影图与高程阴影，但贴图会增加内存、采样与透明混合成本；矢量背景也不天然比已有阴影便宜。

对规则圆角，可评估 API 30 已有的圆角绘制、BitmapShader、可裁剪 Outline 或加载阶段变换；对复杂动态轮廓，再评估 Path 裁剪。原生圆角路径可能已经足够高效，不要把某一次“去圆角后变快”推广成所有圆角都该烘焙成图片。

动画过程中尽量固定轮廓、阴影和内容，单独改变位置或缩放；若必须同步变化多种效果，分别做开关定位实际瓶颈。

### 4.3 半透明：减少重复混合，同时保持视觉语义

大面积半透明叠层通常会增加像素混合与带宽成本。先排查是否存在多个同色蒙层在做同一件事，再决定合并；不同颜色、不同区域和不同混合模式不能直接相加 alpha。

例如三层同区域的黑色蒙层，alpha 分别为 `0x33`、`0x22`、`0x11`，在普通 source-over 混合下，合并 alpha 应按以下公式计算：

```text
a = 1 - (1 - a1) × (1 - a2) × (1 - a3)
  = 1 - (1 - 51/255) × (1 - 34/255) × (1 - 17/255)
  ≈ 0.3529
```

换算为 8 位 alpha 约为 `0x5A`（即 `#5A000000`），而不能写成简单相加得到的 `#66000000`。落地后仍需核对颜色空间、量化与实际截图差异。

把半透明改成不透明会改变后景可见性，仅在设计允许时适用。另外，父 View 的整体 `alpha` 可能要求对子元素先分组再混合，不能假定它与每个子 View 分别设置 alpha 完全等价。

### 4.4 过度绘制：删除看不见且确实多余的背景

Window、根布局、Fragment、item、卡片层层都设背景时，容易产生重复绘制。可用开发者选项的“调试 GPU 过度绘制”着色找热点，再逐层移除做对照（[Android 渲染检查文档](https://developer.android.com/topic/performance/rendering/inspect-gpu-rendering)）。

> **边界提醒：** 布局层级数不等于实际绘制次数，裁剪、遮挡与实现优化会改变结果；过度绘制着色也无法覆盖所有离屏 pass、独立 Surface 或 GPU 成本。画面颜色变浅只能证明相关重复绘制减少，不能直接等同于整个卡顿问题已解决。

Window 背景是否移除取决于页面是否始终完整覆盖窗口。启动瞬间、页面转场、透明区域和异常状态都要回归，切忌看到 Fragment 有背景就无条件调用 `window.setBackgroundDrawable(null)`。

### 4.5 图片：控制解码尺寸，分别看 CPU 与 GPU 准备

大图缩小显示的主要风险在于解码成本、内存、上传量与纹理缓存压力。采样成本还与输出像素数、滤波方式及缓存命中有关，不能简单认为“原图大十倍，采样次数就多十倍”。

定位时记录实际解码宽高、配置和显示区域。例如 [Glide 的 ViewTarget](https://bumptech.github.io/glide/doc/targets.html) 会根据 View 尺寸等信息推导目标大小，仅凭 `.load(url).into(imageView)` 一行代码不足以证明它加载了原始尺寸。

实践建议：

- 优先按显示需求请求图片尺寸，避免每帧替换或修改大块像素。
- 静态圆角可对比加载阶段变换与运行时圆角路径的 CPU 转换、缓存大小与 GPU 收益；注意加载阶段完成圆角后，显示时仍有采样和混合成本，并非“运行时零成本”。
- 区分预取、预解码与纹理上传：预解码主要减少后续 CPU 工作，不保证首次显示前 GPU 纹理已就绪。API 30 的 [Bitmap.prepareToDraw()](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/graphics/java/android/graphics/Bitmap.java) 在硬件加速环境下会发起异步上传，仍需验证缓存是否保留以及最终展示是否复用了同一位图。
- 为预取设置数量和尺寸上限，避免为了消除首现尖刺，反而把当前在用纹理挤出缓存。

### 4.6 自定义绘制：区分对象复用、指令复用与像素缓存

复用 `Paint`、`Path`、`Shader` 减少的是 CPU 分配与准备工作，不直接等于减少 GPU 绘制；DisplayList 复用减少的是录制工作；位图缓存或硬件 layer 复用已有像素，才可能减少复杂内容的重复栅格化，同时带来纹理内存与采样代价。

因此优先拆分**静态背景**与**动态曲线**，让刷新只触发变化部分；只有静态内容重复绘制成本确实很高时，再评估位图或硬件 layer，并按尺寸、内容、主题设置失效条件，避免在 `onDraw()` 里重建缓存。

`saveLayer()` 用于隔离一组绘制并在恢复时统一合成。仅传入 `null` Paint 并不等于给这组内容设置了半透明。下面是 API 30 可用的分组透明绘制示例（`layerBounds` 为预先计算的效果范围，`contentBitmap` 为已准备的位图）：

```kotlin
val checkpoint = canvas.saveLayerAlpha(layerBounds, 128)
try {
    canvas.drawBitmap(contentBitmap, null, layerBounds, null)
    // 此处可继续绘制需要共同参与本次分组透明合成的内容。
} finally {
    canvas.restoreToCount(checkpoint)
}
```

若只有单张图片且无需分组隔离，通常可直接对比设置绘图 Paint 的 alpha，省去不必要的 layer；对多元素重叠场景，移除 layer 前须验证混合视觉是否一致。

> **API 30 边界提醒：** 关于 `invalidate(Rect)`，[View.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/core/java/android/view/View.java) 文档已说明自 API 21 起由框架计算更新范围，建议直接调用 `invalidate()`。在硬件加速路径下，传入小矩形不能保证 GPU 只绘制局部；更可靠的做法是减少无效更新、合理拆分绘制节点，再观察实际 damage 与绘制成本。

### 4.7 动画：减少布局与录制，不许诺“GPU 不重画”

`translationX/Y`、`scaleX/Y` 等属性动画通常能避免每帧修改布局尺寸，也更容易复用绘制记录。但普通 View 不是独立的 SF layer，改变 RenderNode 属性后，HWUI 仍可能需要重新绘制到窗口 buffer。

下面的 API 30 示例以固定布局尺寸做缩放，用于对比“改宽度”与“改显示变换”的成本差异（假定动画前已设置好初始 `scaleX`）：

```kotlin
view.pivotX = 0f
view.animate()
    .scaleX(1f)
    .setDuration(300L)
    .start()
```

注意缩放会改变内容显示比例，与真正改变布局宽度的视觉和交互语义不同，需结合产品效果取舍。对内容不变但内部绘制复杂的 View，可实验性在动画期间启用临时硬件 layer，但要权衡首次生成、显存占用与缓存失效代价，不宜无条件常驻；大面积 `alpha` 动画仍可能带来混合与离屏成本，也不能一概视为便宜操作。

### 4.8 视频与图层：先确认是否真的改变了合成路径

普通 View 层级通常绘制进同一个窗口 buffer，多个 View 不等于多个 HWC layer。SurfaceView 通常对应独立 Surface，TextureView 内容通常参与应用窗口绘制，两者需分别分析。

HWC（硬件合成器）能承接哪些图层组合取决于设备能力、格式、缩放、变换、透明度、保护内容和带宽等约束。**半透明覆盖层或圆角并非必然触发 GPU 合成**，实际存在 DEVICE、CLIENT 以及混合策略，应以目标设备结果为准（[AOSP SurfaceFlinger 与 HWC 说明](https://source.android.com/docs/core/graphics/surfaceflinger-windowmanager)）。

可尝试缩小视频控制层覆盖范围、固定变换、去掉多余叠层，但每次实验必须**同时记录 App 绘制和 SF 合成**——如果 App 等待下降而 SF 合成变重，成本可能只是转移了。

API 30 上可结合 `dumpsys SurfaceFlinger`、layer 信息、系统 trace 和厂商合成诊断确认策略（具体字段随设备变化）。不要把“显示硬件层更新”等调试着色当成 HWC 分配结果，正式对照时也不要开启“停用 HW 叠加层”，否则会主动改变合成路径。

## 五、在 API 30 上怎么验收

### 5.1 同时看等待、帧阶段与呈现

完整的验收至少需要三条证据：**目标调用链的长尾下降**、**交互阶段帧间隔更稳定**、**视觉与资源代价可接受**。GPU completion 监测区间只是其中一项。

对普通 HWUI 窗口，可先用 `gfxinfo` 辅助检查帧阶段。在主机终端执行以下采集模板（将包名替换为目标应用，在 `reset` 与 `framestats` 之间完成固定操作）：

```sh
adb shell dumpsys gfxinfo com.example.app reset
# 在设备上执行固定的滑动或动画操作。
adb shell dumpsys gfxinfo com.example.app framestats > framestats.txt
```

解析 `framestats.txt` 时，以实际输出的表头为准，剔除无效记录并区分首帧与稳定交互帧。重点关注以下几列语义：

| 关键表头字段 | 含义与使用边界（API 30） |
|---|---|
| `IntendedVsync` / `Vsync` | 帧计划与实际开始的 VSYNC 时间戳，可用于观察主线程是否起跑延迟 |
| `FrameCompleted` | Android 11 的 [CanvasContext.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/renderthread/CanvasContext.cpp) 在 CPU 提交路径调用 `markFrameCompleted()`，**不能直接当成屏幕实际显示时间**，也不能简单等同 GPU fence signal |
| `GpuCompleted` | `CanvasContext.cpp` 回看较早帧，通过 `native_window_get_frame_timestamps()` 取得 acquire 时间并补记该列；若设备输出包含有效值，可辅助确认 buffer 渲染完成时机，但仍不是实际呈现时间，缺失值也不能当成零耗时 |

`gfxinfo` 主要服务 HWUI 窗口，不能覆盖所有视频、游戏或独立 Surface 的呈现。要辅助检查目标 layer 的呈现节奏，可在支持的设备上使用 SF latency 数据（先查准确 layer 名，再采集）：

```sh
adb shell dumpsys SurfaceFlinger --list
# 将 TARGET_LAYER 替换为上一条输出中的准确名称。
adb shell dumpsys SurfaceFlinger --latency 'TARGET_LAYER' > layer-latency.txt
```

该接口在 [Android 11 SurfaceFlinger.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/SurfaceFlinger.cpp) 中提供，但是否记录到足够有效时间戳需在目标机实测。数据为有限历史窗口，统计时需排除零值、未完成值和重复采样；拿不到数据时标为不可用，不能据此宣称没有掉帧。

持续动画或滚动时，可根据有效呈现时间戳统计间隔与长尾（静态页面不更新是正常现象，视频也可能以低于屏幕刷新率的帧率生产内容）。60 Hz 刷新周期约 16.67 ms，90 Hz 约 11.11 ms，120 Hz 约 8.33 ms——这些只是节奏参照，不等于监测线程每次等待的硬性预算。

### 5.2 把结论留成可复测的记录

每次优化至少沉淀以下四类信息：

- **测试条件**：机型、系统构建、GPU / 驱动、渲染后端、刷新率、温度区间、功耗模式、页面数据量、缓存状态与操作时长。
- **实验内容**：唯一改动、控制开关、实际影响的模块，以及布局或合成路径是否变化。
- **测量结果**：原始 trace、有效样本数、统计口径、P50 / P95、长间隔比例，并按进程和等待类型分别记录。
- **代价与回归**：内存、首次打开耗时、画质、内容更新、视频层级，以及低端设备表现。

过度绘制着色、屏幕柱状图等调试可视化仅用于定位；正式性能对照务必关闭这些会增加绘制负担的开关，并保持两组 trace 配置一致。保留效果开关和固定操作脚本，后续改动才具备可重复对比的基础。

## 实战排查与优化一页速查表

| 你看到的现象 | 第一步先查什么 | 常见根因方向 | 对应章节 |
|---|---|---|---|
| `GPU completion` 轨出现长 `waiting` | 确认所属进程（App 还是 SF）及监测队列前后依赖 | App 渲染慢、SF CLIENT 合成重、GPU 排队或降频 | 1.1、1.3 |
| RT 的 `queueBuffer` 内出现长 `waitForever` | 对照上一笔提交的 `acquireFence` 与是否跨进程 Binder | EGL 生产节流等待上一笔 GPU 工作完成 | 1.2 |
| RT 的 `dequeueBuffer` 耗时变长 | 查 BufferQueue 槽位状态、消费者释放速度与 `releaseFence` | 下游消费积压、显示节奏或 buffer 分配成本 | 1.2 |
| SF 侧 `latchBuffer` 出现 `!fenceHasSignaled()` | 查对应 layer 的提交时序与 App 侧 fence 完成时机 | 输入 buffer 尚未就绪，该 layer 本次未接收新内容 | 1.3 |
| `flush commands` 本身很长 | 查 RT CPU 状态、纹理准备、驱动提交与内部同步 | 资源上传、驱动提交开销或 CPU 调度迟延 | 2.1、3.1 |
| 确认 App 绘制重，不知哪个组件拖慢 | 固定基线 → 保留占位做单变量效果开关 → 子模块二分 → A/B/A 复测 | 实时模糊、阴影/圆角、大面积半透明、大图、自绘离屏、视频叠层 | 3.2、四 |

下一次看到长 `waiting for GPU completion N`，先沿进程、调用链和 fence 依赖找到真正受阻的阶段，再决定是降低 App 绘制成本、调整合成方式，还是处理调度与资源争用。具体效果的归因，最终落在可重复的对照实验上。

## 参考源码与文档

以下源码均固定为 `android-11.0.0_r1`，正文已在对应结论处链接。SDK 文档用于 API 边界说明，不能代替目标系统源码。

| 源码 / 文档 | 本文核查内容 |
|---|---|
| [Surface.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/libs/gui/Surface.cpp) | `FenceMonitor`、GPU completion 与 HWC release 监测入口 |
| [BufferQueueProducer.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/libs/gui/BufferQueueProducer.cpp) | EGL 生产节流、等待空闲槽位 |
| [Fence.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/libs/ui/Fence.cpp) | `waitForever` 的 ATRACE 打点与 `sync_wait` |
| [BufferLayer.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/BufferLayer.cpp)、[BufferQueueLayer.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/BufferQueueLayer.cpp) | 接收 buffer 的 fence 检查及例外 |
| [Output.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/CompositionEngine/src/Output.cpp)、[RenderSurface.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/CompositionEngine/src/RenderSurface.cpp) | SF CLIENT（GPU）合成输出与入队路径 |
| [SkiaPipeline.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/pipeline/skia/SkiaPipeline.cpp)、[SkiaRecordingCanvas.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/pipeline/skia/SkiaRecordingCanvas.cpp) | DisplayList 录制与 `flush commands` 实际打点 |
| [SkiaOpenGLPipeline.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/pipeline/skia/SkiaOpenGLPipeline.cpp)、[SkiaVulkanPipeline.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/pipeline/skia/SkiaVulkanPipeline.cpp) | 两类后端的交换路径 |
| [CanvasContext.cpp](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/libs/hwui/renderthread/CanvasContext.cpp)、[SurfaceFlinger.cpp](https://android.googlesource.com/platform/frameworks/native/+/android-11.0.0_r1/services/surfaceflinger/SurfaceFlinger.cpp) | `FrameCompleted` / `GpuCompleted` 统计与 `--latency` 接口 |
| [Canvas.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/graphics/java/android/graphics/Canvas.java)、[View.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/core/java/android/view/View.java)、[Bitmap.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/graphics/java/android/graphics/Bitmap.java) | API 30 绘制接口、失效更新、`prepareToDraw` 与 layer 语义 |
| [RenderEffect](https://developer.android.com/reference/android/graphics/RenderEffect)、[FrameTimeline](https://perfetto.dev/docs/data-sources/frametimeline) | API 31 / Android 12 的版本边界 |
