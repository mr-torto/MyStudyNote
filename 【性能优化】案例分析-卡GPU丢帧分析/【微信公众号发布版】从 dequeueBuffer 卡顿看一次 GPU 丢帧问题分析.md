# 【性能优化】从 dequeueBuffer 卡顿看一次 GPU 丢帧问题分析

> 本文通过一个新机型性能摸底中遇到的丢帧案例，梳理从 trace 现象、BufferQueue 生产者-消费者模型、SurfaceFlinger 合成过程，到 GPU fence 等待的完整分析路径。
>
> 核心结论是：本案例中的丢帧不是 SurfaceFlinger 合成逻辑本身卡顿，而是 GPU 绘制完成时间延后，导致 SurfaceFlinger 无法及时消费 App 提交的 buffer，进而让 App 后续 `dequeueBuffer` 受阻。

先给出这篇文章最重要的判断：

**这类问题的排查重点，不是看到 `dequeueBuffer` 卡就只盯 BufferQueue，而是要继续确认 buffer 为什么没有及时回到可用状态。**

---

## 目录

- 一、案例中的现象
- 二、分析思路
  - 2.1 app-sf 的生产者-消费者模型中，buffer 的流向
  - 2.2 什么情况下会导致 dequeueBuffer 卡住
  - 2.3 再看 sf 的合成过程是否卡顿
  - 2.4 sf 合成没卡，为什么 sf 会延后消费 buffer
  - 2.5 从 waiting for GPU completion 反推 GPU 绘制完成延后
- 三、总结分析结论
- 参考资料

---

## 一、案例中的现象

某个新机型性能摸底时，发现安装相同 app 版本的情况下，新机型从 trace 查看到的帧率低很多。

通过抓取 trace 分析发现，主要卡在 app 进程的 RenderThread 线程的 `dequeueBuffer` 阶段。

![卡在 app 进程 RenderThread 线程的 dequeueBuffer 阶段 trace 截图](./RenderThread-dequeueBuffer卡顿trace.png)

计算帧率为 `45.94fps`。这里计算时抛掉了前面明显的按键之后 layout 耗时，因为该问题原因已知。

![计算帧率：45.94fps](./帧率计算45.94fps.png)

从现象上看，问题不是普通的主线程耗时，也不是布局阶段耗时，而是 RenderThread 在获取下一帧可用 buffer 时被阻塞。

因此，后续分析重点放在两个方向：

- App 和 SurfaceFlinger 之间的 BufferQueue 流转；
- GPU 绘制完成时间对 SurfaceFlinger 消费 buffer 的影响。

---

## 二、分析思路

首先明确一点：`dequeueBuffer` 是从 SurfaceFlinger 相关的 BufferQueue 中获取一个可用 buffer。

如果这个函数耗时，说明**获取 buffer 的过程卡住了**。

要解释这个现象，需要先看 App 和 SurfaceFlinger 之间的 buffer 是如何流转的。

---

## 2.1 app-sf 的生产者-消费者模型中，buffer 的流向

先建立整体图景。

下图中，曲线代表跨进程，实线代表进程内访问。

![buffer 的流向示意图](./app-sf的生产者-消费者模型.png)

App 侧作为生产者，不断生产新的 GraphicBuffer；SurfaceFlinger 作为消费者，负责消费这些 buffer 并参与后续合成。

只有当消费者及时消费并释放 buffer 后，生产者后续才能继续拿到可复用的空闲 buffer。

---

## 2.2 什么情况下会导致 dequeueBuffer 卡住？

有了上述 buffer 流向，其实不难看出：

当三个 buffer 都已经 `queueBuffer` 到 BufferQueue 中，但 SurfaceFlinger 侧没有及时合成完毕并释放 buffer 时，App 侧自然就无法及时拿到新的可用 buffer。

这时候，`dequeueBuffer` 就会被卡住。

也就是说，`dequeueBuffer` 卡住不一定表示 `dequeueBuffer` 本身有问题，它更可能是下游消费节奏变慢之后，在 App 侧表现出来的结果。

---

## 2.3 再看 sf 的合成过程是否卡顿？

接下来需要继续确认：是不是 SurfaceFlinger 的合成逻辑本身卡住了？

![SurfaceFlinger 合成过程 trace](./SurfaceFlinger合成过程trace.png)

从上述 trace 截图分析，SurfaceFlinger 合成逻辑本身并没有明显卡顿。

因此，问题的重点不在 SurfaceFlinger 合成阶段本身，而在于：

**SurfaceFlinger 是否能够按预期及时拿到一个已经绘制完成、可以参与合成的 buffer。**

---

## 2.4 sf 合成没卡，为什么 sf 会延后消费 buffer？

这个问题涉及 RenderThread 提交绘制指令给 GPU 的时机。

RenderThread 工作大致可以分为几个阶段：

- `syncFrameState`
- `dequeueBuffer`
- `eglSwapBuffers`
- `flush commands`
- `queueBuffer`

其中，`eglSwapBuffers` 可以简单理解为“把画好的画交给显示系统”。但这里要特别注意：这个说法只是便于理解，实际过程并不等于 GPU 已经完成绘制。

下面这段流程重点看 `queueBuffer`：它提交的是带有 fence 的 GraphicBuffer。

```text
eglSwapBuffers(display, surface)
└── eglSwapBuffersWithDamageKHR()  （优化版，只更新脏区域）
    │
    ├── [GL 路径] 隐式 glFlush（如未 flush）
    │
    ├── ① EGL Layer 处理
    │   └── 通知 EGLSurface 准备交换
    │
    ├── ② ANativeWindow::queueBuffer()
    │   └── 将带有 fence 的 GraphicBuffer
    │       提交给 BufferQueue
    │
    ├── ③ SurfaceFlinger 唤醒
    │   └── BufferQueue 通知 SF 有新帧
    │
    └── ④ dequeueBuffer（下一帧准备）
        └── 从 BufferQueue 取下一个空闲 buffer
```

`flush commands` 可以理解为“告诉 GPU 开始干活”。注意，这里只是把准备好的指令提交给 GPU，并不代表 GPU 的 pipeline 一定立即开始执行，何时开始由 GPU 自己的 command 调度决定。

下面是面向渲染后端的简化流程，重点看最后的提交动作。

```text
flush commands
└── SkiaOpenGLPipeline::draw() 或 SkiaVulkanPipeline::draw()
   └── skgpu::ganesh::FlushAndSubmit()
       ├── GrDirectContext::flush(flushInfo)
       │   ├── ① OpsTasks 排序与合并
       │   ├── ② RenderPass 构建
       │   ├── ③ 资源上传
       │   └── ④ 生成底层 API 调用
       │
       └── GrDirectContext::submit(syncCpu=false)
           ├── GL 路径：glFlush()
           └── VK 路径：vkQueueSubmit()
```

![RenderThread 工作阶段](./RenderThread工作阶段.png)

到这里先记住一个关键点：

**App 把 buffer 提交给 BufferQueue，不代表 GPU 已经真正完成了这个 buffer 的绘制。**

---

## 2.5 从 waiting for GPU completion 反推 GPU 绘制完成延后

继续看 trace 时，还有一个比较关键的现象：在 App 进程 RenderThread 下方的 GPU completion 相关轨道上，可以看到类似 `waiting for GPU completion xxx` 的等待片段。

这个现象不能直接简单翻译成“GPU 卡住了”。更稳妥的分析方式，是先追问三个问题：

- 这个等待发生在谁消费 buffer 的过程中？
- 它等待的对象是不是这个 buffer 对应的 GPU 绘制完成信号？
- 这个等待是否会影响 SurfaceFlinger 及时消费 buffer，进而影响 App 后续 `dequeueBuffer`？

要回答这几个问题，需要回到 Android 图形栈里的同步机制。

Android 官方同步框架文档里有一个关键描述：App 可以把要在 GPU 中执行的工作加入队列，GPU 随后开始绘制；即使图像还没有真正写入内存，系统也会把 buffer 指针和一个表示 GPU 何时完成工作的 fence 一起传递给窗口合成器。

这句话对应到本案例，就是：

**`queueBuffer` 只是把 buffer 和 fence 提交给 BufferQueue，并不代表 GPU 已经完成这个 buffer 的绘制。**

源码层面也能对应上这个机制。

Android 图形栈通过 `Fence` 表示跨 CPU、GPU、HWC 的异步同步点。真正需要读取或合成某个 buffer 时，消费者需要等待这个 buffer 对应的 fence signal。

对 SurfaceFlinger 来说，它拿到 App 提交的 buffer 后，还需要确认 acquire fence 是否已经 signal。只有这样，SurfaceFlinger 才能安全地把这个 buffer 用于合成。

因此，`waiting for GPU completion xxx` 这类 trace 片段的判断价值，不在于它的名字里出现了 GPU，而在于它说明消费者正在等待某个 buffer 对应的 GPU 完成信号。

结合前面的 BufferQueue 状态，可以按下面的顺序理解：

1. App 侧已经通过 `queueBuffer` 把 buffer 提交给 BufferQueue。
2. SurfaceFlinger 到了消费这个 buffer 的时机。
3. 但这个 buffer 携带的 acquire fence 还没有 signal。
4. SurfaceFlinger 不能安全读取这个 buffer，只能等待 GPU completion。
5. 等待时间变长后，SurfaceFlinger 消费 buffer 的时机延后。
6. 空闲 buffer 释放不及时，App 后续 `dequeueBuffer` 就可能被卡住。

所以，更稳妥的推论方式不是把 `dequeueBuffer` 卡顿直接等同于 GPU 卡顿，而是按下面的链路逐层确认：

```text
RenderThread dequeueBuffer 卡住
└── BufferQueue 中空闲 buffer 不足
    └── sf 没有及时释放/消费已提交的 buffer
        └── trace 出现 waiting for GPU completion
            └── sf 等待 acquire fence signal
                └── GPU 对该 buffer 的绘制完成时间延后
```

按照这个架构设计，就会出现一个关键点：

**通过 `queueBuffer` 提交给 BufferQueue 的 buffer，可能还没有被 GPU 真正绘制完成。这时候即使 vsync-sf 到来，SurfaceFlinger 也无法立即 `acquireBuffer` 进行合成。**

下图可以辅助理解 SurfaceFlinger 侧的 fence 机制。

![SurfaceFlinger fence 机制](./SurfaceFlinger-fence机制.png)

在 Android 中，App 提交 buffer 给 SurfaceFlinger 时，通常会携带一个 Acquire Fence。这个 Fence 代表 GPU 对该 buffer 的渲染进度。

当 vsync-sf 到达时，SurfaceFlinger 必须检查这个 Fence 是否已经 signal，也就是 GPU 是否已经真正把画面画完。

---

## 三、总结分析结论

这个案例的关键点不在主线程，也不在 SurfaceFlinger 合成逻辑本身，而在 GPU 绘制完成时间延后。

完整链路可以概括为：

1. App 侧 RenderThread 在 `eglSwapBuffersWithDamageKHR` 附近提交 GPU command buffer，并通过 `queueBuffer` 把 buffer 提交给 BufferQueue。
2. buffer 被提交给 BufferQueue，并不代表 GPU 已经完成绘制，SurfaceFlinger 还需要等待对应的 Acquire Fence signal。
3. 如果 GPU 绘制完成时间延后，即使 vsync-sf 到来，SurfaceFlinger 也无法立即消费这个 buffer 参与合成。
4. SurfaceFlinger 消费 buffer 的时机延后后，BufferQueue 中可复用的空闲 buffer 释放不及时，App 后续 `dequeueBuffer` 就可能被卡住。
5. 因此，trace 上看到的 RenderThread `dequeueBuffer` 耗时，本质上是 GPU 绘制完成时间延后在 App 侧表现出来的连锁结果。

所以，本案例可以归因于卡 GPU 导致的丢帧。

分析类似问题时，不能只看 App 侧 `dequeueBuffer` 耗时，也不能只盯 BufferQueue 是否有空闲 buffer，而要继续确认 buffer 为什么没有及时回到可用状态：是 SurfaceFlinger 合成阶段本身慢了，还是 acquire fence 一直没有 signal，导致 SurfaceFlinger 无法及时消费 App 提交的 buffer。

这个分析方法不只适用于 `dequeueBuffer` 卡顿。遇到 `queueBuffer` 异常耗时时，也可以沿着 BufferQueue 状态、消费者消费节奏和 fence signal 时机继续排查。

只是两者处在 buffer 流转链路的不同阶段：

- `dequeueBuffer` 更关注 App 为什么拿不到空闲 buffer；
- `queueBuffer` 更关注 App 提交 buffer 的过程为什么被阻塞或变慢；
- 两者可以使用同一套 BufferQueue + fence 分析框架，但不能直接把原因等同。

---

## 参考资料

- Android Open Source Project：同步框架  
  https://source.android.google.cn/docs/core/graphics/sync?hl=zh-cn

---

## 发布前检查

- 图片需要在微信公众号后台或排版工具中重新上传，不能直接依赖本地相对路径。
- 代码块建议在排版工具中选择等宽字体样式，避免树形结构错位。
- 发布到公众号前，建议使用 mdnice、墨滴、微信 Markdown 编辑器等工具预览后再复制到公众号后台。
