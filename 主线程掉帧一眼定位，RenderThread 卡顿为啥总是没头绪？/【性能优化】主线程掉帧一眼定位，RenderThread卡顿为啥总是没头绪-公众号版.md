# RenderThread 5 阶段 + SF fence 机制全解析

:::intro[导读]
主线程掉帧，看一眼 trace 就能定位到 measure/layout/draw 或者 binder 调用。可 RenderThread 一旦卡住，往往只留下一句"绘制超时"，你想深挖却完全没头绪。这篇文章从 RenderThread 一帧内的 5 个工作阶段拆起，顺着 GPU 异步执行这条线索，讲清楚 SurfaceFlinger 为什么会跳帧、trace 上的 `fence unsignaled` 和 `waiting for GPU completion` 到底代表什么，让"没头绪"变成"有方向"。
:::

## 一、主线程 vs RenderThread：为什么后者掉帧总没头绪

Android 原生的 UI 绘制流程里，主线程我们再熟悉不过，分析掉帧也比较容易定位。常见的卡 binder 调用、布局层级过深导致 measure / layout / draw 耗时，这些都能从 trace 中一眼看到，改哪一行代码都心里有数。

RenderThread 则是另一副面孔——问题往往指向不明、定位困难。同样是掉帧，看到主线程一目了然，看到 RenderThread 就只剩摊手。

![主线程掉帧和 RenderThread 卡顿的定位差异](公众号配图/01-mainthread-vs-renderthread.png)
*主线程问题通常能落到业务代码；RenderThread 问题经常需要跨 native、GPU、SF 多层分析。*

原因主要有三层。

### 1、RenderThread 渲染耗时没有明确指向

RenderThread 一旦出现耗时，要么是系统层面的逻辑引起，要么就是绘制工作过大，导致 GPU 渲染时间超时。这两类问题里，应用侧真正能优化的只有后者，方式无非是减少过度绘制层数、精简动画效果、精简模糊/渐变/阴影这些开销较高的效果。

改完再测、测完再看，整个优化链路远没有主线程那么清晰。比如：绘制超时了，具体是哪个效果吃掉了性能？对应到应用层哪个方法调用？这些都没有明确指向。

### 2、RenderThread 渲染逻辑在 native 层实现，阅读难度较大

这个其实也好理解。要和底层渲染接口通信，把应用层的渲染指令转成 Android 图形栈底层的指令，本身就是很贴近硬件的实现。用 Java 来做性能完全不够，甚至很多接口 Java 层根本访问不到。

### 3、需要和 SurfaceFlinger 关联分析，而应用层不了解 SF 工作原理

![图像数据流](https://i-blog.csdnimg.cn/direct/5a3cf72070024c279dacc54aa40fa2ae.png)

*图片引用自 [Android Systrace 基础知识 - Vsync 解读](https://www.androidperformance.com/2019/12/01/Android-Systrace-Vsync/#Android-%E5%9B%BE%E5%BD%A2%E6%95%B0%E6%8D%AE%E6%B5%81%E5%90%91)*

想要从"没头绪"变成"有头绪"，第一步就得把 RenderThread 自己在做什么先看清楚。

---

## 二、RenderThread 工作的 5 个阶段

![RenderThread 工作的 5 个阶段](公众号配图/02-renderthread-five-stages.png)
*第三步 flush commands 是整条链路的关键：CPU 只负责提交指令，不等待 GPU 真正画完。*

RenderThread 在一帧内的完整流程是：**syncFrameState → dequeueBuffer → flush commands → eglSwapBuffersWithDamageKHR → queueBuffer**。各阶段的职责如下。

**1、syncFrameState**：主线程和渲染线程同步数据，这是渲染线程真正开始干活前的准备阶段。

**2、dequeueBuffer**：从 SurfaceFlinger 维护的 BufferQueue 中获取一个可用的 buffer，接下来的绘制内容都会画到这个 buffer 上。

**3、flush commands**：CPU 侧构建 GPU 指令，把 GPU 指令提交到 GPU 的指令队列。

> [!important] 这一步是异步的
> GPU 真正何时开始渲染，由 GPU 自身的调度决定。CPU 把指令提交完就不再等它执行，这也是后面很多问题的根源——CPU 认为"活已经交出去了"，但 GPU 可能还没画完。

**4、eglSwapBuffersWithDamageKHR**：执行 buffer 交换，把绘制目标切走。

**5、queueBuffer**：把已经提交过 GPU 指令的 buffer 归还给 BufferQueue，BufferQueue 中的可用数量 +1，等待 SF 消费。

---

## 三、SF 合成 buffer 时，如何保证 GPU 已把内容渲染完成

上一节我们提到，flush commands 是把 GPU 指令传递给 GPU，通知它开始绘制。注意 GPU pipeline 具体何时开始，由 GPU 自己的 command 队列决定，并不是同步就一定开始，可能在传递指令后延迟一定时间才启动。

关键在于：这一步并不阻塞等 GPU 绘制完成。指令传递给 GPU 之后，RenderThread 就继续做 buffer 交换（eglSwapBuffersWithDamageKHR），再把 buffer 归还给 BufferQueue。

>>> 于是 SF 在合成时就面临一个问题：等它拿到这块 buffer 去做合成时，GPU 可能还没画完。

> [!tip] Android 的实际选择
> 为了不打乱 VSYNC-sf 的节奏，Android 采用**跳帧**策略——如果 acquireBuffer 时 GPU 还没画完，本帧就不合成，等下一个 VSYNC-sf 再来重新判断 buffer 是否 ready。

一旦触发这条路径，就会在 trace 的应用进程 GPU tid 轨道上产生 `waiting for GPU completion id` 这样的 trace tag：

![GPU 线程的 waiting for GPU completion 的 trace 截图](https://i-blog.csdnimg.cn/direct/9199e4a5df864360af159e1cd9e0a939.png)

> [!note] 关于这个 GPU 线程的误解
> 截图里的 GPU 15043 这个线程，代表的**并不是** GPU 真正执行绘制的线程，它仅代表 CPU 侧等待 GPU 绘制完成的过程。GPU 真正的执行是在硬件侧，CPU 只是在挂起等 fence signal。

### SF 发现 buffer 未 ready 时的两种决策

SF 合成时需要等 GPU 完成的过程，也就是 SF 的 fence 同步机制。

![SurfaceFlinger 通过 acquireFence 判断本帧是否可合成](公众号配图/03-sf-fence-decision.png)
*如果 acquireFence 已 signal，说明 GPU 已完成绘制，本帧可以正常合成；如果未 signal，SF 通常选择跳过本帧，等待下一次 VSYNC-sf。*

结合上图 trace，SF 在发现 buffer 未 ready 时有两条可选路径：

- **方案 A（阻塞等 fence）**：等 GPU 完成 → 再合成。会打乱 VSYNC-sf 节奏，实际不采用。
- **方案 B（跳帧）**：放弃 latch，本帧不合成，sleep 约 16ms，等下一帧 VSYNC。**实际就是走这条路**。

绝大多数情况下 SF 选择方案 B，目的是保住 VSYNC-sf 的节奏。这也正是 trace 截图里看到的现象：本帧被 skip，等下一个 VSYNC-sf 再判断 buffer 是否 ready。

### fence 机制的理解

在 Android 中，App 提交（Queue）Buffer 给 SF 时通常会携带一个 Acquire Fence，这个 Fence 代表了 GPU 对该 Buffer 的渲染进度。当 VSYNC-sf 到达时，SF 必须检查这个 Fence 是否已经 signal，也就是 GPU 是否已经真正把画面画完。

放大前面那张 trace 截图可以看到，SF 的 commit 385807 这次任务，trace 打印显示 fence 是 unsignaled 状态。

![SF 的 commit 385807 这次任务，trace 打印也能看到 fence 是 unsignaled 状态](https://i-blog.csdnimg.cn/direct/5df09e7c55ef4d39ba866b9e5174411e.png)

对应源码：

- [源码定位（transactionReadyBufferCheck 附近）](https://cs.android.com/android/platform/superproject/+/android-latest-release:frameworks/native/services/surfaceflinger/SurfaceFlinger.cpp;l=2654?q=TransactionHandler:flushTransactions&sq=&ss=android%2Fplatform%2Fsuperproject)
- [完整文件：frameworks/native/services/surfaceflinger/SurfaceFlinger.cpp](https://cs.android.com/android/platform/superproject/+/android-latest-release:frameworks/native/services/surfaceflinger/SurfaceFlinger.cpp)

源码节选（已重排缩进、精简无关分支，保留关键判断逻辑）：

```text
TransactionHandler::TransactionReadiness
SurfaceFlinger::transactionReadyBufferCheck(
        const TransactionHandler::TransactionFlushState& flushState) {

    // 1. 判断 acquireFence 是否已 signal（GPU 是否已完成对该 buffer 的绘制）
    const bool fenceSignaled =
            !acquireFenceAvailable ||
            s.bufferData->acquireFence->getStatus() != Fence::Status::Unsignaled;

    if (!fenceSignaled) {
        // 2. fence 未 signal：判断是否允许在未 signal 状态下 latch
        const bool allowLatchUnsignaled =
                shouldLatchUnsignaled(s,
                                      transaction.states.size(),
                                      flushState.firstTransaction)
                && layer->isSimpleBufferUpdate(s);

        if (allowLatchUnsignaled) {
            // 2.1 允许 latch unsignaled：打上对应 trace tag
            SFTRACE_FORMAT("fence unsignaled try allowLatchUnsignaled %s",
                           layer->name.c_str());
            ready = TransactionReadiness::NotReadyUnsignaled;
        } else {
            // 2.2 不允许 latch：标记为 NotReady，本帧跳过合成
            ready = TransactionReadiness::NotReady;

            // 事务在队列中滞留超过 4s，上报 stall
            auto& listener = s.bufferData->releaseBufferListener;
            if (listener &&
                (flushState.queueProcessTime - transaction.postTime) >
                        std::chrono::nanoseconds(4s).count()) {
                mTransactionHandler.onTransactionQueueStalled(
                        transaction.id,
                        {.pid         = layer->ownerPid.val(),
                         .layerId     = layer->id,
                         .layerName   = layer->name,
                         .bufferId    = s.bufferData->getId(),
                         .frameNumber = s.bufferData->frameNumber});
            }

            // 关键：trace 中看到的 "fence unsignaled xxx" 就是从这里打印出来的
            SFTRACE_FORMAT("fence unsignaled %s", layer->name.c_str());
            return TraverseBuffersReturnValues::STOP_TRAVERSAL;
        }
    }

    // ... 其余逻辑省略
}
```

把这段判断浓缩成一张表，可以更快理解 fence 状态到 readiness 的映射关系：

| acquireFence 状态 | 是否满足 allowLatchUnsignaled | 判定结果 | trace 表现 |
|---|---|---|---|
| 已 signal | —— | Ready，本帧正常合成 | 无异常 tag |
| 未 signal | 满足（simple buffer update） | NotReadyUnsignaled | `fence unsignaled try allowLatchUnsignaled` |
| 未 signal | 不满足 | NotReady，跳过本帧 | `fence unsignaled`，STOP_TRAVERSAL |
| NotReady 且队列滞留 > 4s | —— | 额外上报 stall | `onTransactionQueueStalled` |

---

## 四、从"没头绪"到"有方向"

回到开头那个问题：主线程掉帧一眼定位，RenderThread 卡顿为啥总是没头绪？答案其实就藏在这篇文章里。

RenderThread 的一帧工作可以拆成 syncFrameState、dequeueBuffer、flush commands、eglSwapBuffersWithDamageKHR、queueBuffer 五步。其中 flush commands 是**异步**的，CPU 把指令扔给 GPU 之后并不等待。这一步"甩手不管"的设计，正是 RenderThread 耗时不像主线程那样有明确指向的根源——你在 trace 上看到 RenderThread 卡住了，真正的耗时可能发生在你根本看不见的 GPU 硬件侧。

由于 GPU 绘制异步，App 提交 buffer 时会附带一个 acquireFence 代表 GPU 的完成进度。SF 在 VSYNC-sf 到达时通过 `transactionReadyBufferCheck` 检查 fence 状态：已 signal 则正常合成；未 signal 且不满足 latch unsignaled 条件时，SF 选择跳帧而非阻塞，以保住 VSYNC 节奏，代价是本帧不显示新内容，trace 上表现为 `fence unsignaled` 与 `waiting for GPU completion`。

>>> 定位 RenderThread 卡顿的两条线索：一是 flush commands 到 queueBuffer 之间 CPU 侧的绘制指令构建耗时，二是 GPU 侧完成时间是否延后导致 SF 跳帧。

![定位 RenderThread 卡顿的两条线索](公众号配图/04-renderthread-debug-clues.png)
*不要只盯 RenderThread 一个线程，要同时拆 CPU 侧的指令构建耗时，以及 GPU / SF 侧的 fence 与跳帧链路。*

看清 fence 与 VSYNC-sf 的配合关系，你在 trace 上再看到 `fence unsignaled` 就不会一脸茫然，而是能顺着这条线索追下去——RenderThread 掉帧从此不再"没头绪"。

:::end[如果这篇对你分析 RenderThread 卡顿有帮助，欢迎点赞、在看]
:::
