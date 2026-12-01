@[TOC](主线程掉帧一眼定位，RenderThread 卡顿为啥总是没头绪？)

## 目录

- [一、为什么要梳理RenderThread各工作阶段的逻辑？](#一为什么要梳理renderthread各工作阶段的逻辑)
    - [1、RenderThread线程渲染耗时无明确指向性](#1renderthread线程渲染耗时无明确指向性)
    - [2、RenderThread渲染逻辑在native层实现，阅读难度较大](#2renderthread渲染的逻辑代码并不是在java层实现而是转到了native层需和底层渲染接口打交道阅读起来难度较大)
    - [3、需要和SurfaceFlinger进程关联分析](#3需要和sf进程关联分析而应用层不了解sf工作原理)
- [二、RenderThread工作的5个阶段](#二renderthread工作的5个阶段)
    - [1、syncFrameState：主线程与渲染线程数据同步](#二renderthread工作的5个阶段)
    - [2、dequeueBuffer：从BufferQueue获取可用buffer](#二renderthread工作的5个阶段)
    - [3、flush commands：构建并提交GPU指令（异步）](#二renderthread工作的5个阶段)
    - [4、eglSwapBuffersWithDamageKHR：执行buffer交换](#二renderthread工作的5个阶段)
    - [5、queueBuffer：将buffer重新入队BufferQueue](#二renderthread工作的5个阶段)
- [三、SurfaceFlinger合成buffer时如何保证GPU已将内容渲染完成？](#三sf合成buffer时如何保证gpu已经将其内容渲染完成)
    - [3.1 GPU未完成时SF的两种决策：阻塞等待 vs 跳帧](#三sf合成buffer时如何保证gpu已经将其内容渲染完成)
    - [3.2 fence机制的理解](#fence机制的理解)
    - [3.3 源码分析：transactionReadyBufferCheck中的fence判断](#fence机制的理解)

---

### 一、为什么要梳理RenderThread各工作阶段的逻辑？
&nbsp;&nbsp;&nbsp;&nbsp;对于Android原声的UI绘制流程，主线程我们再熟悉不过了，因此分析丢帧问题也比较好定位原因，从而进行优化，比如：常见的卡binder调用、布局负责层级过于负责导致measure/layout/draw过程耗时，都能从trace明显看到。

#### 1、RenderThread线程渲染耗时无明确指向性
&nbsp;&nbsp;&nbsp;&nbsp;RenderThread一般出现耗时，要么系统层面逻辑引起，要么就是绘制工作过大，导致GPU渲染时间超时。

&nbsp;&nbsp;&nbsp;&nbsp;这两个问题对于应用来说，只能尝试优化后者，无非就是减少过度绘制层数、精简动画效果、精简一些模糊、渐变、阴影的效果。优化后代码，再进行测试验证，整个优化链路来说，并没有像主线程那么清晰有明确指向。比如：绘制超时了，具体是啥效果比较耗费渲染性能导致的？或者说具体是对应到应用层的哪个方法调用引起的？这都是没有明确指向的。

#### 2、RenderThread渲染的逻辑代码，并不是在java层实现，而是转到了native层需和底层渲染接口打交道，阅读起来难度较大
这个其实也好理解，毕竟要和比较底层的渲染接口通信了，应用层的渲染指令，转成android图形渲染底层的指令，这些都是比较底层的实现了，用java来实现，性能完全不够看，甚至都没法直接访问到。

#### 3、需要和sf进程关联分析，而应用层不了解sf工作原理
![图像数据流](https://i-blog.csdnimg.cn/direct/5a3cf72070024c279dacc54aa40fa2ae.png)
图片引用自：[
Android Systrace 基础知识 - Vsync 解读](https://www.androidperformance.com/2019/12/01/Android-Systrace-Vsync/#Android-%E5%9B%BE%E5%BD%A2%E6%95%B0%E6%8D%AE%E6%B5%81%E5%90%91)

### 二、RenderThread工作的5个阶段
![RenderThread工作的5个阶段](https://i-blog.csdnimg.cn/direct/16cd6a6ab18c42dd8349b820b03cb3a5.png)

RenderThread 一帧内的完整流程如下：

```mermaid
flowchart LR
    A["1. syncFrameState<br/>主线程 ↔ 渲染线程<br/>同步数据"]
        --> B["2. dequeueBuffer<br/>从 BufferQueue<br/>取一个可用 buffer"]
    B --> C["3. flush commands<br/>CPU 构建 GPU 指令<br/>提交到 GPU 指令队列<br/>(异步，不等待完成)"]
    C --> D["4. eglSwapBuffersWithDamageKHR<br/>执行 buffer 交换"]
    D --> E["5. queueBuffer<br/>把 buffer 归还 BufferQueue<br/>BufferQueue 数量 +1"]

    style C fill:#fff3cd,stroke:#e0a800
```

各阶段职责说明：

* **1、syncFrameState**：主线程和渲染线程同步数据。
* **2、dequeueBuffer**：从 SurfaceFlinger 维护的 BufferQueue 队列中获取一个可用的 buffer。
* **3、flush commands**：CPU 侧构建 GPU 指令，把 GPU 指令提交到 GPU 的指令队列。何时真正开始 GPU 渲染，由 GPU 自身调度决定，这里是**异步逻辑**，CPU 不再等待指令执行完成。
* **4、eglSwapBuffersWithDamageKHR**：执行 buffer 的交换。
* **5、queueBuffer**：把已经提交过 GPU 指令的 buffer 提交到 BufferQueue，BufferQueue 的 buffer 数量 +1。
### 三、sf合成buffer时如何保证GPU已经将其内容渲染完成？
&nbsp;&nbsp;&nbsp;&nbsp;RenderThread执行渲染的几步中flush commands是把GPU指令传递给GPU，通知GPU需要开始绘制buffer内容，注意这里GPU的pipeline真正何时开始，是由gpu自己的command队列决定的，并不是同步就一定开始的，可能会在传递指令后延迟一定时间开始。

&nbsp;&nbsp;&nbsp;&nbsp;但是这个步骤并不是同步阻塞式的等GPU绘制指令完成的，把指令传递给GPU后，就继续执行buffer交换(eglSwapBuffersWithDamageKHR)、重新把buffer推到sf的BufferQueue中了。所以从这个逻辑中，就能发现有个问题，就是sf在收到vsync-sf信号时，acquireBuffer操作需要做合并时，还需要等待这个buffer上的gpu绘制工作完成（***注意：这里实际上android系统为了保持vsync-sf信号的节奏不被打乱，是才采用了跳帧的方式，也就是等下一个vsync-sf信号达到时执行合成再看buffer有没有ready再决定是否逻辑合成逻辑***），如果遇到要做合并时还未绘制完成，就会在trace的应用进程的GPU tid轨道上的上产生“waiting for GPU completion id”这样的trace tag：
![GPU线程的waiting for GPU completion id的trace截图](https://i-blog.csdnimg.cn/direct/9199e4a5df864360af159e1cd9e0a939.png)
**注意**：这里GPU 15043这个线程，代表的并不是GPU的执行绘制线程，仅代表的是CPU等GPU绘制逻辑完成的过程。

sf合成时需要等GPU完成的过程->也就是sf的fence同步机制。
![sf合成时需要等GPU完成的过程](https://i-blog.csdnimg.cn/direct/7cfe8d8f20b74cd5ab4709bc812e2927.png)
分析以上 trace 的过程，SF 发现 buffer 未 ready 时有两种可能的决策路径：

```mermaid
flowchart TD
    V["VSYNC-sf 到达"] --> C{"buffer 是否 ready?<br/>(GPU 是否完成绘制)"}
    C -- "是" --> OK["正常 latch<br/>参与本帧合成"]
    C -- "否" --> D{"SF 决策"}

    D -- "方案 A: 阻塞等 fence<br/>(会打乱 VSYNC 节奏)" --> W["等 GPU 完成 → 再合成"]
    D -- "方案 B: 跳帧<br/>(实际采用)" --> S["放弃 latch<br/>本帧不合成<br/>sleep ~16ms<br/>等下一帧 VSYNC"]

    style S fill:#f8d7da,stroke:#dc3545
    style W fill:#e2e3e5,stroke:#6c757d
    style OK fill:#d4edda,stroke:#28a745
```

结论：绝大多数情况下 SF 选择**方案 B（非阻塞跳帧）**，目的是**不打乱 VSYNC-sf 的节奏**。这也正是前面 trace 截图中观察到的现象——本帧被 skip，等到下一个 VSYNC-sf 再重新判断 buffer 是否 ready。
#### fence机制的理解
&nbsp;&nbsp;&nbsp;&nbsp;在 Android 中，App 提交（Queue）Buffer 给 SF 时，通常会携带一个 Acquire Fence。这个 Fence 代表了 GPU 对该 Buffer 的渲染进度。当 VSYNC-sf 到达时，SF 必须检查这个 Fence 是否已经 signal（即 GPU 是否已经真正把画面画完了）。
重新放大了看上面的trace截图，可以看到sf的commit 385807这次任务，从trace打印也能看到fence 是unsignaled状态！
![sf的commit 385807这次任务，从trace打印也能看到fence 是unsignaled状态](https://i-blog.csdnimg.cn/direct/5df09e7c55ef4d39ba866b9e5174411e.png)
相关源码链接：
- [源码定位（transactionReadyBufferCheck 附近）](https://cs.android.com/android/platform/superproject/+/android-latest-release:frameworks/native/services/surfaceflinger/SurfaceFlinger.cpp;l=2654?q=TransactionHandler:flushTransactions&sq=&ss=android%2Fplatform%2Fsuperproject)
- [完整文件：frameworks/native/services/surfaceflinger/SurfaceFlinger.cpp](https://cs.android.com/android/platform/superproject/+/android-latest-release:frameworks/native/services/surfaceflinger/SurfaceFlinger.cpp)

源码节选（为方便阅读，已重排缩进、精简无关分支，保留关键判断逻辑）：

```cpp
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

            // 事务在队列中滞留超过 4s，上报 stall，便于问题定位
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

将上面这段判断逻辑抽象成流程图，可以更直观地看清 fence 状态如何决定本次事务的 readiness：

```mermaid
flowchart TD
    S["transactionReadyBufferCheck<br/>进入判断"] --> F{"acquireFence<br/>是否已 signal?"}
    F -- "已 signal" --> R1["Ready<br/>本帧可以正常合成"]
    F -- "未 signal" --> A{"是否满足<br/>allowLatchUnsignaled?<br/>(shouldLatchUnsignaled<br/>&& isSimpleBufferUpdate)"}
    A -- "是" --> R2["NotReadyUnsignaled<br/>trace: fence unsignaled try<br/>allowLatchUnsignaled"]
    A -- "否" --> R3["NotReady<br/>trace: fence unsignaled<br/>→ STOP_TRAVERSAL"]
    R3 --> Q{"队列滞留 > 4s?"}
    Q -- "是" --> ST["onTransactionQueueStalled<br/>上报 stall 事件"]
    Q -- "否" --> END["跳过本帧合成"]
    ST --> END

    style R1 fill:#d4edda,stroke:#28a745
    style R2 fill:#fff3cd,stroke:#e0a800
    style R3 fill:#f8d7da,stroke:#dc3545
    style ST fill:#f5c6cb,stroke:#dc3545
```

---

### 四、总结

RenderThread 的一帧工作可以拆成 syncFrameState、dequeueBuffer、flush commands、eglSwapBuffersWithDamageKHR、queueBuffer 五步，其中 flush commands 是**异步**的，CPU 把指令扔给 GPU 之后并不等待，这也是 RenderThread 耗时问题不像主线程那样有明确指向的根源。

由于 GPU 绘制异步，App 提交 buffer 时会附带一个 acquireFence 代表 GPU 的完成进度。SF 在 VSYNC-sf 到达时通过 `transactionReadyBufferCheck` 检查 fence 状态：已 signal 则正常合成；未 signal 且不满足 latch unsignaled 条件时，SF 选择跳帧而非阻塞，以保住 VSYNC 节奏，代价是本帧不显示新内容，trace 上表现为 "fence unsignaled" 与 "waiting for GPU completion"。

因此定位 RenderThread 相关卡顿时，思路应从两条线索切入：一是 flush commands 到 queueBuffer 之间 CPU 侧的绘制指令构建耗时，二是 GPU 侧完成时间是否延后导致 SF 跳帧。看清 fence 与 VSYNC-sf 的配合关系，才能从"绘制超时"这类模糊现象中找到具体的优化方向。

