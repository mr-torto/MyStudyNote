# 【性能优化】卡GPU掉帧？这套曲线定位法帮你揪出元凶

在之前的文章 [《主线程掉帧一眼定位，RenderThread 卡顿为啥总是没头绪？》](../主线程掉帧一眼定位，RenderThread%20卡顿为啥总是没头绪？/【性能优化】主线程掉帧一眼定位，RenderThread卡顿为啥总是没头绪-公众号版.md) 中，我们已经拆解过 `waiting for GPU completion xxx` 的产生原理：
* `RenderThread` 一帧内 5 个阶段中 `flush commands` 是异步的，CPU 把 GPU 指令扔出去就不等；
* `SurfaceFlinger` 在 VSYNC-sf 到达时检查 `acquireFence`，未 signal 就跳帧，trace 上表现为 `fence unsignaled` 与 `waiting for GPU completion`。

那篇文章解决了"是不是卡 GPU"这个定性分析问题。本文承接下一步：**已经确认卡在 GPU 绘制上，App 侧具体怎么优化？** 

换句话说，App `RenderThread` 出现 `dequeueBuffer` / `queueBuffer` 长耗时、SurfaceFlinger 侧出现 `waiting for GPU completion xxx` 时，如何一步步收敛到具体的 UI 效果，并在不砍效果的前提下把每帧 GPU 成本降下来。

![app进程gpu completion轨道](images/trace-app-gpu-completion-tracks.png)

优化重点不是简单"砍 UI 效果"（当然，遇到低端设备实在优化不动的情况，也可以根据设备配置决定去掉一部分效果，也就是"分级优化思想"），而是把每帧实时执行的 GPU 工作降下来：
* 减少重复绘制、
* 减少大面积混合、
* 减少离屏渲染、
* 减少实时采样、
* 减少不必要的 buffer 上传。
* ...

## 目录

- [一、曲线定位：从"卡 GPU"收敛到"具体效果"](#一曲线定位从卡-gpu-收敛到具体效果)
  - [1.1 `flush commands` 和 `Canvas.drawXxx()` 到底是什么关系](#11-flush-commands-和-canvasdrawxxx-到底是什么关系)
- [二、哪些 UI 效果最容易拖慢 GPU，怎么优化](#二哪些-ui-效果最容易拖慢-gpu怎么优化)
- [三、优化完怎么验收和沉淀](#三优化完怎么验收和沉淀)
- [参考资料](#参考资料)

## 一、曲线定位：从"卡 GPU"收敛到"具体效果"

已经确认是 GPU 每帧工作量过重之后，还有一个绕不过去的现实：**`waiting for GPU completion xxx` 不能直接告诉你是哪个 View 的哪个效果导致的。** 到了 fence 等待这一阶段，问题已经从 View 语义层退化成了 GPU 命令和 buffer 同步问题，View 名称、XML 层级、业务组件名都不会保留在等待点里。

既然不能正向定位，就反过来做实验：**先圈范围，再关效果，再对比 trace。** 目标不是"命中某个方向"，而是走到"确认根因 → 出可落地方案 → 通过 trace/帧率验收"的完整闭环。

```mermaid
flowchart TD
    S[已确认卡 GPU：<br/>SF 侧 waiting for GPU completion<br/>或 App RT 侧 dequeueBuffer/queueBuffer 变长] --> A1[圈定页面和触发操作]
    A1 --> A2[抓 trace 建立基线：<br/>wait fence 时长、掉帧数、帧率]
    A2 --> B1[按高风险效果分类<br/>blur / 阴影 / 半透明 / 过度绘制 / 大图 / 自定义绘制 / 合成]
    B1 --> B2[按类别做单变量开关实验]
    B2 --> B3{wait fence 是否明显下降}
    B3 -->|否| B4[换下一类效果继续] --> B2
    B3 -->|是| C1[命中瓶颈效果]

    C1 --> C2[在页面内二分子模块<br/>顶部区 / 列表 item / 弹窗层 / 视频叠层]
    C2 --> C3{是否收敛到具体子 View 或组件}
    C3 -->|否| C4[缩小 item 类型 / 隐藏局部 View<br/>再次对比 trace] --> C2
    C3 -->|是| D1[继续下钻到具体属性<br/>圆角 / 阴影半径 / blur 半径 / 图片尺寸 / saveLayer]

    D1 --> D2{单属性回退能否恢复 wait fence}
    D2 -->|不能| D3[属性不是主因，回到 C2 继续拆分] --> C2
    D2 -->|能| E1[确认根因]

    E1 --> E2[出低成本方案：<br/>预计算 / 缓存 / 降采样 / 缩小作用区域 /<br/>按显示尺寸加载 / 动便宜属性]
    E2 --> E3[灰度或本地落地新方案]
    E3 --> F1[再抓 trace 验收：<br/>wait fence、掉帧、帧率、视觉一致性]
    F1 --> F2{验收是否通过}
    F2 -->|否| F3[方案调整或换方向] --> E2
    F2 -->|是| G1[记录结论 + 沉淀性能开关<br/>形成回归基线]
```

![曲线定位完整方法论流程](images/case-locate-methodology.png)

*图 1-1：从看到 wait fence 现象，到收敛效果、下钻子 View 和具体属性，再到出方案、验收、沉淀的完整闭环。*

三个要点。
* 第一，命中效果之后不是结束，而是继续做"页面内子模块二分"和"属性级下钻"两步，把范围从"某类效果"压缩到"某个子 View 的某个属性"。
* 第二，出方案时明确要求"低成本还原效果"，而不是直接砍功能，避免优化和视觉设计冲突。
* 第三，最后加"再抓 trace 验收 → 记录结论 + 沉淀开关"一步，把这次定位固化为可回归的基线。

按这个方法排查时，建议按下面的顺序做效果开关实验，通常收益从高到低：先关实时 blur 或毛玻璃，再关复杂阴影和发光，再关半透明蒙层和渐变遮罩，然后去掉列表 item 背景和重复容器背景，降低图片尺寸或关闭圆角裁剪，暂停滚动中的复杂动画，最后简化 WebView、视频、地图上方的覆盖层。每关一类效果都重新抓一次 trace，只看 `waiting for GPU completion xxx`、帧率和掉帧数量是否有变化。

三个典型场景可以直接对照：

| 场景 | trace 现象 | 先怀疑什么 | 实验开关 | 判断结果 |
|---|---|---|---|---|
| Feed 页快速滑动 | RT 侧 `dequeueBuffer` 变长，SF 侧出现 `waiting for GPU completion 18ms~25ms` | item 大图圆角、阴影、重复背景 | 关闭 item 阴影，图片改非圆角，去掉 item 重复背景 | 关闭阴影无明显变化，图片非圆角后下降明显，优先优化图片裁剪 |
| 弹窗出现动画 | 弹窗弹出时连续 3 帧 wait fence 超预算 | 全屏背景 blur、半透明蒙层 | blur 改静态截图，蒙层改局部区域 | blur 静态化后等待明显下降，说明实时 blur 是主因 |
| 视频播放页滑出控制层 | SurfaceFlinger 合成压力上升，RT 偶发等待 | 视频上方半透明控制层、圆角裁剪 | 控制层背景改不透明，减少全屏透明 View | wait fence 和合成耗时下降，说明图层混合压力过高 |

![Feed 页滑动场景 trace 对比](images/case-feed-scroll-trace.png)

*图 1-2：Feed 页快速滑动场景下，图片改非圆角前后的 trace 对比。*

![弹窗动画 blur 场景 trace 对比](images/case-dialog-blur-trace.png)

*图 1-3：弹窗弹出场景中，实时 blur 静态化前后的 trace 对比。*

![视频控制层混排 trace 对比](images/case-video-overlay-trace.png)

*图 1-4：视频播放页控制层从半透明改成不透明前后的合成路径和 wait fence 对比。*

复杂页面可以提前给高风险效果留开关，方便定位。这些开关不一定暴露给用户，只用于本地调试、灰度验证或性能实验：

```mermaid
flowchart TD
    A[页面级开关]
    A --> B[enableRealtimeBlur]
    A --> C[enableCardShadow]
    A --> D[enableImageRoundCorner]
    A --> E[enableGradientMask]
    A --> F[enableItemAnimation]
    A --> G[enableTransparentOverlay]
```

排查时建议维护一张实验记录表，避免优化过程变成口头判断：

| 实验编号 | 改动 | wait fence | 帧率 | 结论 |
|---|---|---|---|---|
| A0 | 原始版本 | 20ms 左右 | 42fps | 有明显 GPU 等待 |
| A1 | 关闭实时 blur | 7ms 左右 | 56fps | blur 是主要方向 |
| A2 | blur 改降采样缓存 | 8ms 左右 | 55fps | 保留效果且收益接近 |
| A3 | 恢复 blur，关闭阴影 | 18ms 左右 | 44fps | 阴影不是主要瓶颈 |

真实项目里不一定要写得很复杂，但至少要保留"改了什么、指标怎么变、结论是什么"。这套方法的价值在于：不依赖 trace 直接告诉你 View 名称，而是通过可重复实验，把"GPU completion 变慢"逐步收敛到"哪个页面、哪个模块、哪类效果、哪种实现方式"。

### 1.1 `flush commands` 和 `Canvas.drawXxx()` 到底是什么关系

分析 `RenderThread` 时，经常会遇到一个问题：应用层明明只写了几个 `canvas.drawXxx()`，为什么到了 `flush commands` 附近就只剩下一批看不懂的 GPU 命令？能不能把两者做成一张一对一映射表？

先说结论：**可以建立“候选对应关系”，但不能建立稳定的一对一关系。** `Canvas.drawXxx()` 是业务层绘制语义，`flush commands` 则是 Skia 把当前帧积累的 GPU 工作提交给 OpenGL ES 或 Vulkan 后端的阶段。两者中间还隔着 `RenderNode/DisplayList` 录制、DisplayList 重放、Skia 优化、离屏渲染、纹理上传、批处理和驱动转换。

整体链路可以简化成：

```text
应用主线程
View.draw() / onDraw()
        ↓
Canvas.drawRect() / drawPath() / drawBitmap() / drawText() ...
        ↓
RecordingCanvas 将绘制操作录制到 RenderNode 的 DisplayList
        ↓
RenderThread
遍历 RenderNode 树并重放 DisplayList
        ↓
Skia 将绘制原语转换、合并或拆分为 GPU workload
        ↓
flush / submit commands
把积累的命令提交给 OpenGL ES 或 Vulkan
        ↓
GPU 执行几何处理、纹理采样、像素着色、混合和离屏 pass
```

这里最容易混淆的是：`flush commands` 不是某一个 `canvas.drawXxx()` 的执行名称，也不是“把某个 View 画出来”的独立 slice。它更像一次批量发车：前面录制和重放过程中积累的多个绘制操作，可能在这里一起提交。

常见 API 可以按下面的方式建立候选映射：

| 应用层实现 | DisplayList/Skia 候选原语 | GPU 侧主要工作 | 常见放大因素 |
|---|---|---|---|
| `canvas.drawColor()`、`drawPaint()` | 清屏或覆盖整个裁剪区的 paint op | 大面积像素写入、混合 | 全屏半透明颜色会增加 fill rate 和混合成本 |
| `canvas.drawRect()` | `drawRect`；特定 Paint 下也可能走通用 path/shader 路径 | 矩形几何、片元填充 | 面积大、数量多、半透明叠加、复杂 Shader |
| `canvas.drawRoundRect()` | `drawRRect`；复杂效果下可能退化为 path 或 mask | 圆角覆盖、抗锯齿、片元着色 | 圆角半径、阴影、渐变、图片裁剪、列表中大量重复 |
| `canvas.drawCircle()`、`drawOval()` | `drawOval` 或椭圆类几何原语 | 曲线覆盖、抗锯齿 | 大面积半透明、模糊和阴影 |
| `canvas.drawLine()`、`drawLines()` | line 或 stroke path | 线段展开、抗锯齿 | 线段数量、虚线 `PathEffect`、粗描边、重复重画 |
| `canvas.drawPath()` | `drawPath`，随后可能做曲线细分、三角化、模板或覆盖计算 | 几何生成、覆盖率和抗锯齿 | Path 节点多、自交、频繁变化、描边、阴影、复杂裁剪 |
| `canvas.drawBitmap()`、`drawImage()` | `drawImage` / `drawImageRect` | 纹理上传或复用、采样、缩放、混合 | Bitmap 过大、首次上传、每帧换图、缩放、圆角裁剪、双线性采样 |
| `canvas.drawText()` | 文本 blob/glyph run 绘制 | 字形整形后的 glyph atlas 查找、字形栅格化或上传、纹理采样 | 大量不同字号/字体、动态文本、首次出现的字形、阴影和描边 |
| `canvas.drawVertices()` | vertices/mesh 绘制 | 顶点处理、三角形光栅化、纹理采样 | 顶点数量、每帧重建数组、复杂混合和 Shader |
| `canvas.clipRect()` | 矩形裁剪状态 | scissor、裁剪相交或直接剔除 | 通常较轻，但多层嵌套会增加状态复杂度 |
| `canvas.clipPath()` | path clip | stencil、coverage mask 或离屏裁剪方案 | 复杂 Path、抗锯齿、大面积裁剪、每帧变化 |
| `canvas.saveLayer()`、`saveLayerAlpha()` | 建立离屏 layer，恢复时再合成 | 分配中间纹理、额外渲染 pass、再次采样与混合 | layer 面积大、层级嵌套、每帧创建、与模糊/Xfermode 组合 |
| `Paint.setShader()` 渐变或 BitmapShader | shader draw | 每像素计算或纹理采样 | 大面积渐变、多重采样、半透明覆盖 |
| `Paint.setShadowLayer()`、高程阴影 | 阴影 mask、模糊及合成，具体路径随版本和形状变化 | mask 生成、blur、额外 pass 和混合 | 阴影半径大、动态轮廓、大量卡片同时绘制 |
| `RenderEffect.createBlurEffect()` | RenderNode/Skia 图像滤镜 | 离屏输入、横纵向或等价多 pass 采样、合成 | 全屏、高分辨率、大半径、内容持续变化 |

这张表描述的是“高概率指令族”，不是源码层面永远固定的函数对照。原因主要有四类。

第一，**一个 `drawXxx()` 可能拆成多个 GPU pass。** 例如 `saveLayer + blur + restore`，业务上看像一次效果绘制，底层可能经历离屏目标创建、内容绘制、模糊处理和最终合成；`drawText()` 也可能附带新字形栅格化和 glyph atlas 上传。

第二，**多个 `drawXxx()` 可能合并成一批命令。** 相同渲染状态、纹理和混合方式的矩形或图片，有机会被 Skia 批处理后统一提交。因此看到一个 command buffer 或一次 draw batch，不代表应用层只有一次 `drawRect()` 或 `drawBitmap()`。

第三，**部分调用可能被裁剪或跳过。** 完全落在 clip 外、透明度为零、被遮挡或 DisplayList 无需重录的内容，可能不会形成预想中的 GPU 工作；反过来，即使主线程这帧没有重新执行某个 `View.onDraw()`，RenderThread 仍可能重放之前录制的 DisplayList。

第四，**后端和版本会改变最终形态。** 同一个 `drawPath()`，在不同 Android 版本、Skia 版本、GPU 型号以及 OpenGL ES/Vulkan 后端上，可能采用不同的细分、mask、stencil 或 coverage 方案。到了厂商驱动内部，命令还会继续重排和调度。

来看两个代码到候选指令的例子。

```kotlin
override fun onDraw(canvas: Canvas) {
    canvas.drawRoundRect(cardRect, 24f, 24f, cardPaint)
    canvas.drawBitmap(avatar, null, avatarRect, imagePaint)
    canvas.drawText(title, textX, textY, textPaint)
}
```

不能把它机械地理解为 GPU 最终严格执行三条命令。更准确的映射是：

```text
drawRoundRect
    → 圆角矩形覆盖/着色

drawBitmap
    → 图片纹理准备或复用 + drawImageRect + 采样/混合

drawText
    → glyph run/text blob + glyph atlas 准备 + 纹理采样/混合

三类工作经过 Skia 排序、批处理或资源准备后
    → 在一次或多次 flush/submit 中提交
```

如果再套一层模糊：

```kotlin
val checkpoint = canvas.saveLayer(null, null)
canvas.drawBitmap(background, null, bounds, null)
canvas.restoreToCount(checkpoint)
view.setRenderEffect(
    RenderEffect.createBlurEffect(30f, 30f, Shader.TileMode.CLAMP)
)
```

候选映射就不再只是 `drawBitmap → 贴纹理`，而更接近：

```text
创建或取得离屏渲染目标
    → drawImageRect 到中间纹理
    → blur 图像滤镜产生额外采样/pass
    → 将结果合成回目标 buffer
    → flush/submit
```

所以，在 `flush commands` 或 GPU 等待时间异常时，这张映射表应该这样用：

1. 先从页面代码中盘点高风险 API，重点搜索 `saveLayer`、`clipPath`、`drawPath`、`drawBitmap`、`drawText`、`setShadowLayer`、`RenderEffect` 和自定义 Shader。
2. 再按表里的“GPU 侧主要工作”归类：是几何复杂、纹理上传、fill rate、透明混合，还是离屏多 pass。
3. 给对应效果增加开关，做单变量实验。例如先去掉 blur，再去掉圆角裁剪，再把动态 Path 换成缓存 Bitmap，每次都对比相同操作路径的 trace。
4. 如果需要继续下钻，在 debug 包里给关键 `View` 的录制或业务绘制区间增加自定义 trace，并结合 Perfetto 的主线程、RenderThread、FrameTimeline 和 GPU counter 一起看。自定义 trace 能帮助建立时间相关性，但不会自动穿透 Skia 和驱动，变成严格的 GPU 命令归因。

最终能可靠判断的是“哪类应用绘制更可能造成哪类 GPU 工作，以及关闭哪个效果后等待时间是否下降”；不能仅凭 `flush commands` 可靠判断“具体哪一条 GPU 命令来自哪个 `View` 的第几行 `canvas.drawXxx()`”。这也是为什么实际定位仍要回到前面的曲线定位法：**先建立候选映射，再通过效果开关和单变量 trace 对比完成因果确认。**

## 二、哪些 UI 效果最容易拖慢 GPU，怎么优化

排查 `waiting for GPU completion xxx` 时，下面这几类效果是最应该优先检查的对象。每类先说"为什么会拉长 wait fence"，再说"不砍效果怎么优化"。

核心思路：不是取消效果，而是把每帧实时计算成本降下来，让效果从"每帧实时重算"变成"低成本复用"。

### 2.1 模糊与毛玻璃

实时 blur、背景毛玻璃、弹窗后景模糊、列表滚动中的动态模糊都容易增加 GPU 压力。模糊的成本来自额外采样和多次处理，尤其是全屏模糊、大半屏模糊、滚动过程中实时模糊，会把每帧都变成重 GPU workload。

优化优先级：静态背景模糊提前生成 bitmap，不要每帧实时 blur；大面积背景先 downsample，再 blur，最后放大显示；弹窗背景模糊只截取弹窗下方被遮挡的局部区域，不要处理整屏；页面滚动时先使用低质量模糊或静态模糊图，滚动停止后再恢复高质量效果。核心原则：**模糊效果可以保留，但不要让 GPU 每帧处理全分辨率大图。**

反例：每帧对全屏内容做实时 blur。

```kotlin
// 反例：onDraw 里每帧对全屏 bitmap 做 blur
override fun onDraw(canvas: Canvas) {
    val screen = captureWindow()                          // 全分辨率截屏
    val blurred = RenderScriptBlur.blur(screen, 25f)      // 每帧 25px 半径
    canvas.drawBitmap(blurred, 0f, 0f, null)
}
```

更优实现：只在需要时截一次背景，降采样后再 blur，缓存复用；Android 12+ 直接把 blur 交给系统 `RenderEffect`。

```kotlin
// 正例 1：静态截图 + 降采样 + 缓存，弹窗打开时一次性生成
private var blurCache: Bitmap? = null

fun onDialogShow() {
    val behind = captureBehindArea()                                  // 只截弹窗后面
    val small = Bitmap.createScaledBitmap(
        behind, behind.width / 4, behind.height / 4, true             // 先 downsample
    )
    blurCache = RenderScriptBlur.blur(small, 15f)                     // 小图 blur 成本低
}

override fun onDraw(canvas: Canvas) {
    blurCache?.let { canvas.drawBitmap(it, null, dstRect, null) }     // 每帧只贴图
}

// 正例 2：Android 12+ 直接用系统 RenderEffect，GPU 侧硬件加速
view.setRenderEffect(
    RenderEffect.createBlurEffect(15f, 15f, Shader.TileMode.CLAMP)
)
```

### 2.2 阴影、发光与复杂圆角

卡片阴影、外发光、大圆角阴影、动态阴影半径变化，都可能增加离屏渲染和额外混合成本。真正危险的是列表里大量 item 都带复杂阴影，或者动画过程中阴影范围、透明度、圆角不断变化。

优化方向有三个：静态阴影可以切成 `.9.png`、矢量背景或预渲染贴图，视觉效果接近但运行时成本更低；列表 item 里的阴影要谨慎，优先改成统一背景、轻量阴影或局部阴影图；动画过程中尽量不要同时改变阴影半径、圆角、透明度和缩放，可以只动 `translation` 或 `alpha`，把阴影保持为静态层。

反例：动画期间同时改阴影、圆角、缩放。

```kotlin
// 反例:阴影半径、圆角、缩放每帧都变,GPU 每帧重算 shadow layer
ValueAnimator.ofFloat(0f, 1f).apply {
    addUpdateListener { anim ->
        val v = anim.animatedValue as Float
        view.elevation = 20f * v                                      // 阴影半径每帧变
        (view.background as GradientDrawable).cornerRadius = 40f * v  // 圆角每帧变
        view.scaleX = 0.8f + 0.2f * v                                 // 缩放叠加
    }
    start()
}
```

更优实现：阴影和圆角在动画开始前一次性设置好，动画只跑 `translation` / `alpha` 这些便宜属性。

```kotlin
// 正例:阴影保持静态,只动 translationY + alpha
view.elevation = 20f                                                  // 一次性设置
(view.background as GradientDrawable).cornerRadius = 40f              // 一次性设置

ValueAnimator.ofFloat(0f, 1f).apply {
    addUpdateListener { anim ->
        val v = anim.animatedValue as Float
        view.translationY = 100f * (1 - v)                            // 只动位置
        view.alpha = v                                                // alpha 便宜
    }
    start()
}
```

列表 item 更推荐用 `.9.png` 背景代替 `elevation`：

```xml
<!-- 反例:每个 item 都开 CardView 阴影,列表滚动时阴影反复重算 -->
<androidx.cardview.widget.CardView
    app:cardElevation="8dp"
    app:cardCornerRadius="12dp" />

<!-- 正例:静态 .9.png 阴影,运行时只是普通贴图 -->
<FrameLayout
    android:background="@drawable/bg_card_shadow_9patch" />
```

### 2.3 半透明叠层与渐变遮罩

半透明蒙层、透明卡片、渐变遮罩、层层叠加的背景会增加 blending 成本。GPU 需要读取目标像素，再和当前像素混合写回，同一块区域叠得越多，重复读写越多，fill rate 压力越高。

半透明不是不能用，但要控制面积和层数：能用不透明背景表达的不要用半透明背景；蒙层只覆盖必要区域，不要默认全屏铺一层；多层渐变可以合并成一张背景图或一个渐变 drawable；列表滚动时避免 item 内多层 alpha 叠加。如果 UI 上看起来只有一层半透明，但布局里实际有三四层透明 View 叠在一起，就很容易变成 GPU 混合热点。

反例：多层半透明 View 叠出一个"深色遮罩"效果。

```xml
<!-- 反例:全屏 3 层半透明叠加,同一像素被 blend 3 次 -->
<FrameLayout android:layout_width="match_parent" android:layout_height="match_parent">
    <View android:background="#33000000" />                <!-- 底层遮罩 -->
    <View android:background="#22000000" />                <!-- 中层加深 -->
    <View android:background="#11000000" />                <!-- 顶层再加深 -->
</FrameLayout>
```

更优实现：合并成一层不透明或单层半透明，或换成一张渐变 drawable。

```xml
<!-- 正例 1:数学上合并成一层 alpha,减少 2 次 blend -->
<View android:background="#66000000" />

<!-- 正例 2:多层渐变合并成一个 drawable,GPU 只处理一次 -->
<!-- res/drawable/mask_gradient.xml -->
<shape xmlns:android="http://schemas.android.com/apk/res/android">
    <gradient
        android:startColor="#00000000"
        android:centerColor="#33000000"
        android:endColor="#66000000"
        android:angle="270" />
</shape>
```

### 2.4 过度绘制

过度绘制是最常见也最容易被忽略的问题。典型场景：Activity 根布局有背景，Fragment 根布局又有背景，列表 item 容器有背景，内部卡片还有背景，最后图片或内容又完全盖住背景。这些背景视觉上看不出来，但 GPU 仍然要绘制。Android 官方文档也明确把 overdraw 作为 UI 渲染性能重点检查项。

优先检查这些位置：Window 背景、Activity 根布局背景、Fragment 根布局背景是否重复；RecyclerView item 根布局背景和内部卡片背景是否重复；被图片、视频、WebView 完全覆盖的父容器背景是否还在绘制；占位背景在真实内容加载后是否仍然保留。原则：只保留最上层真正可见的背景，删掉下面被完全覆盖的背景。这类优化不改变视觉效果，但能减少 GPU 对同一像素的重复绘制。

反例：4 层背景层层叠加，只有最上面一层可见。

```xml
<!-- 反例:Window/根布局/容器/卡片,4 层白色背景全部会绘制 -->
<!-- styles.xml -->
<style name="AppTheme" parent="Theme.Material3">
    <item name="android:windowBackground">@color/white</item>       <!-- 第 1 层 -->
</style>

<!-- fragment_feed.xml -->
<FrameLayout android:background="@color/white">                     <!-- 第 2 层 -->
    <LinearLayout android:background="@color/white">                <!-- 第 3 层 -->
        <androidx.cardview.widget.CardView
            app:cardBackgroundColor="@color/white">                 <!-- 第 4 层 -->
            <ImageView android:src="@drawable/cover"/>              <!-- 完全盖住 -->
        </androidx.cardview.widget.CardView>
    </LinearLayout>
</FrameLayout>
```

更优实现：Window 背景保留作为兜底，中间层全部去掉，被内容完全覆盖的父容器不设背景。

```kotlin
// 正例 1:进入页面时移除多余的 Window 背景,避免和 Fragment 背景重复
override fun onCreate(savedInstanceState: Bundle?) {
    super.onCreate(savedInstanceState)
    window.setBackgroundDrawable(null)         // 有 Fragment 背景就不需要 Window 背景
    setContentView(R.layout.activity_main)
}
```

```xml
<!-- 正例 2:中间容器不设背景,只保留一层真正可见的 -->
<FrameLayout>                                                       <!-- 无背景 -->
    <LinearLayout>                                                  <!-- 无背景 -->
        <androidx.cardview.widget.CardView
            app:cardBackgroundColor="@color/white">                 <!-- 唯一可见层 -->
            <ImageView android:src="@drawable/cover"/>
        </androidx.cardview.widget.CardView>
    </LinearLayout>
</FrameLayout>
```

### 2.5 图片

图片本身不是问题，问题通常出在尺寸和处理时机。如果加载的原图远大于实际显示尺寸，GPU 需要做更多纹理采样；如果还叠加圆角、遮罩、滤镜、透明度动画，成本会继续增加。列表、瀑布流、Feed 流里最容易出现这个问题，因为图片数量多，滑动时每帧都有新内容进入屏幕。

推荐动作：按 View 实际尺寸请求图片，不要把 2000px 图片显示成 200px；列表缩略图使用缩略图 URL 或图片库 resize 能力；圆角、裁剪、滤镜尽量在图片加载阶段处理，避免每帧运行时裁剪；大图进入页面前预取和预解码，避免滑动过程中同步上传纹理。Android 官方 `Profile GPU Rendering` 里也会把 bitmap 上传相关成本暴露出来，如果某些帧同步/上传时间明显增高，要重点检查图片上传和纹理尺寸。

反例：加载 2000px 原图显示成 200px，运行时再裁圆角。

```kotlin
// 反例:原图直接加载 + ImageView 上叠 clipPath 每帧裁圆角
Glide.with(context)
    .load(url)                                      // 2000x2000 原图
    .into(imageView)                                // 显示区域只有 200x200

class RoundImageView : AppCompatImageView {
    override fun onDraw(canvas: Canvas) {
        val path = Path().apply {
            addRoundRect(RectF(0f, 0f, width.toFloat(), height.toFloat()),
                20f, 20f, Path.Direction.CW)       // 每帧 new Path
        }
        canvas.clipPath(path)                       // 每帧 clipPath,离屏合成
        super.onDraw(canvas)
    }
}
```

更优实现：按显示尺寸请求，圆角交给加载库在解码阶段处理。

```kotlin
// 正例:override 到实际尺寸 + 加载库统一裁圆角,运行时零成本
Glide.with(context)
    .load(url)
    .override(200, 200)                             // 按显示尺寸解码,纹理小
    .transform(CenterCrop(), RoundedCorners(20))    // 解码阶段一次性处理
    .into(imageView)
```

对超长 Feed，建议提前预取和预解码：

```kotlin
// 正例:滚动前对即将进入屏幕的 item 预加载,避免同步上传纹理
recyclerView.addOnScrollListener(object : RecyclerView.OnScrollListener() {
    override fun onScrolled(rv: RecyclerView, dx: Int, dy: Int) {
        val lm = rv.layoutManager as LinearLayoutManager
        val last = lm.findLastVisibleItemPosition()
        for (i in last + 1..last + 3) {              // 预取后 3 个 item
            data.getOrNull(i)?.imageUrl?.let { url ->
                Glide.with(rv.context).load(url)
                    .override(200, 200).preload()
            }
        }
    }
})
```

### 2.6 复杂自定义 View 绘制

复杂 `Path`、频繁 `clipPath`、大量渐变、反复 `saveLayer`、每帧创建 shader 或 bitmap，都会增加 GPU 或 CPU/GPU 之间的协作成本。这类问题在 trace 上不一定表现为 Java 方法长耗时，但会体现在 GPU completion 变慢或上传、同步等待变多。

优化重点不是"少写 draw"，而是区分哪些内容每帧变化、哪些内容不变：不变的复杂背景、刻度、网格、渐变，都缓存成 bitmap 复用；`Path`、`Paint`、`Shader` 等对象提前创建并复用，不要在 `onDraw` 中反复 new；少用大面积 `saveLayer`，能用简单裁剪或预合成图片解决的不要每帧离屏合成；只 invalidate 脏区域，不要轻易触发整屏重绘。判断标准很简单：如果用户看到的内容没有变化，就不应该每帧重新计算和绘制。

反例：`onDraw` 里反复 new 对象、每帧重画不变的刻度、大面积 `saveLayer`。

```kotlin
// 反例:每帧都在创建 Paint/Path/Shader,静态刻度也在每帧重算
class ChartView(context: Context) : View(context) {
    override fun onDraw(canvas: Canvas) {
        val gridPaint = Paint().apply {                       // 每帧 new Paint
            shader = LinearGradient(
                0f, 0f, 0f, height.toFloat(),
                Color.GRAY, Color.TRANSPARENT, Shader.TileMode.CLAMP
            )                                                 // 每帧 new Shader
        }
        // 每帧重画 100 条网格线,即使数据没变
        for (i in 0..100) {
            val y = height * i / 100f
            canvas.drawLine(0f, y, width.toFloat(), y, gridPaint)
        }

        // 大面积 saveLayer 实现半透明合成,离屏渲染
        canvas.saveLayer(
            0f, 0f, width.toFloat(), height.toFloat(),
            null, Canvas.ALL_SAVE_FLAG
        )
        drawDynamicCurve(canvas)
        canvas.restore()
    }

    private fun drawDynamicCurve(canvas: Canvas) { /* ... */ }
}
```

更优实现：静态部分缓存成 bitmap，动态部分单独 `invalidate` 脏区。

```kotlin
// 正例:静态网格一次性画到 bitmap,动态部分只画曲线本身
class ChartView(context: Context) : View(context) {
    private val gridPaint = Paint()                           // 只 new 一次
    private var gridCache: Bitmap? = null                     // 静态缓存

    override fun onSizeChanged(w: Int, h: Int, ow: Int, oh: Int) {
        gridPaint.shader = LinearGradient(
            0f, 0f, 0f, h.toFloat(),
            Color.GRAY, Color.TRANSPARENT, Shader.TileMode.CLAMP
        )                                                     // 尺寸确定后再 new Shader
        gridCache = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val c = Canvas(gridCache!!)
        for (i in 0..100) {                                   // 只画一次
            val y = h * i / 100f
            c.drawLine(0f, y, w.toFloat(), y, gridPaint)
        }
    }

    override fun onDraw(canvas: Canvas) {
        gridCache?.let { canvas.drawBitmap(it, 0f, 0f, null) } // 静态贴图
        drawDynamicCurve(canvas)                              // 只画动态部分
    }

    fun updateLastPoint(x: Float, y: Float) {
        // 只 invalidate 曲线尾部脏区,不触发整屏重绘
        invalidate(x.toInt() - 4, y.toInt() - 4, x.toInt() + 4, y.toInt() + 4)
    }

    private fun drawDynamicCurve(canvas: Canvas) { /* ... */ }
}
```

### 2.7 动画

动画期间最容易把 GPU 压力放大，因为每一帧都要重画。原则：优先使用 `translationX/Y`、`scaleX/Y`、`alpha` 这类只走合成阶段的属性做动画；避免动画过程中频繁改变布局尺寸、圆角半径、阴影半径、模糊半径；大面积动画不要叠加实时 blur、复杂阴影和多层半透明；滚动中降低重效果的质量，滚动停止后再恢复高质量。这不是砍效果，而是把高成本效果从最敏感的连续帧阶段挪开。

反例：动画期间改 `LayoutParams` 触发 `requestLayout`。

```kotlin
// 反例:每帧改 width,触发整棵树 measure/layout + GPU 重画
ValueAnimator.ofInt(0, 500).apply {
    addUpdateListener { anim ->
        val v = anim.animatedValue as Int
        val lp = view.layoutParams
        lp.width = v                                    // 触发 requestLayout
        view.layoutParams = lp
    }
    start()
}
```

更优实现：改 `scaleX` 或 `translationX`，只跑合成阶段，不重新 layout。

```kotlin
// 正例:scaleX 只影响合成阶段,不触发 measure/layout
view.pivotX = 0f                                        // 从左边缩放
ObjectAnimator.ofFloat(view, View.SCALE_X, 0f, 1f)
    .setDuration(300)
    .start()
```

滚动中降级重效果，滚动停止再恢复：

```kotlin
// 正例:滚动期间关掉实时 blur,停止后恢复
recyclerView.addOnScrollListener(object : RecyclerView.OnScrollListener() {
    override fun onScrollStateChanged(rv: RecyclerView, newState: Int) {
        when (newState) {
            RecyclerView.SCROLL_STATE_DRAGGING,
            RecyclerView.SCROLL_STATE_SETTLING ->
                blurView.setRenderEffect(null)          // 滚动中关闭
            RecyclerView.SCROLL_STATE_IDLE ->
                blurView.setRenderEffect(
                    RenderEffect.createBlurEffect(15f, 15f, Shader.TileMode.CLAMP)
                )                                       // 停止后恢复
        }
    }
})
```

### 2.8 图层合成与 HWC 退化

WebView、视频、相机预览、地图、TextureView、SurfaceView 和普通 View 混排时，图层组合更复杂。如果某些图层不能被 HWC 高效处理，SurfaceFlinger 可能退回 GPU 合成。此时即使 App 自己的 View 绘制不重，也可能因为合成路径变化导致 GPU 压力上升。

可尝试的方向：避免在视频或地图上方覆盖大面积半透明 View；避免对 TextureView 或 SurfaceView 做复杂圆角、裁剪、透明动画；能用同一个 View 层表达的效果，不拆成多个独立 Surface 或复杂叠层；对弹窗、遮罩、播放器控制层做局部化处理，减少全屏合成压力。

反例：视频上方覆盖全屏半透明控制层，还叠圆角，触发 GPU 合成。

```xml
<!-- 反例:全屏半透明控制层 + 圆角裁剪,HWC 无法直接合成,退回 GPU -->
<FrameLayout android:layout_width="match_parent" android:layout_height="match_parent">

    <SurfaceView android:id="@+id/video"
        android:layout_width="match_parent" android:layout_height="match_parent"/>

    <!-- 全屏半透明,覆盖整个视频层 -->
    <androidx.cardview.widget.CardView
        android:layout_width="match_parent"
        android:layout_height="match_parent"
        app:cardBackgroundColor="#66000000"
        app:cardCornerRadius="12dp">                       <!-- 圆角裁剪强制离屏 -->
        <ImageView android:id="@+id/play_btn" ... />
        <SeekBar android:id="@+id/seek" ... />
    </androidx.cardview.widget.CardView>
</FrameLayout>
```

更优实现：控制层只覆盖局部（顶部标题栏 + 底部进度条），去掉圆角，中间大面积让 HWC 直通视频层。

```xml
<!-- 正例:控制层只在顶部/底部,中间视频区可以走 HWC overlay 直通 -->
<FrameLayout android:layout_width="match_parent" android:layout_height="match_parent">

    <SurfaceView android:id="@+id/video"
        android:layout_width="match_parent" android:layout_height="match_parent"/>

    <!-- 只覆盖顶部,不设圆角 -->
    <LinearLayout
        android:layout_width="match_parent"
        android:layout_height="48dp"
        android:layout_gravity="top"
        android:background="#66000000">
        <TextView android:id="@+id/title" ... />
    </LinearLayout>

    <!-- 只覆盖底部,不设圆角 -->
    <LinearLayout
        android:layout_width="match_parent"
        android:layout_height="56dp"
        android:layout_gravity="bottom"
        android:background="#66000000">
        <ImageView android:id="@+id/play_btn" ... />
        <SeekBar android:id="@+id/seek" ... />
    </LinearLayout>
</FrameLayout>
```

判断是否退回 GPU 合成，可以打开开发者选项里的"调试 GPU 合成层"，或抓 Perfetto trace 看 SurfaceFlinger 侧的 `HWC` / `GPU` 合成标记；如果原本走 HWC 的 layer 变成了 GPU，就说明当前的叠层组合让硬件合成无法处理，被降级到了 GPU。

## 三、优化完怎么验收和沉淀

### 3.1 验收标准

优化是否有效，不能只看主观流畅感，至少要看三类指标。第一，看 trace：`waiting for GPU completion xxx` 的长尾是否下降，是否还集中出现在同一操作阶段。第二，看帧率和掉帧：FrameTimeline 里的 missed frame、jank frame 是否下降，滑动或动画期间是否稳定在目标刷新率附近。第三，看视觉一致性：优化后效果是否和设计目标一致，是否出现阴影丢失、模糊质量明显下降、图片锯齿、闪烁、层级错误等副作用。

推荐验收口径：

```text
同一机型
同一刷新率
同一页面数据量
同一操作路径
同一抓取时长
对比优化前后 trace 和帧率
```

如果测试条件不一致，很容易把数据波动误判成优化收益。同一操作路径下的优化前后 trace 对比示例：

![优化前后 trace 对比](images/trace-before-after-comparison.png)

*图 3-1：同一操作路径下，优化前后 SurfaceFlinger 侧 `waiting for GPU completion` 与 FrameTimeline 掉帧的 trace 对比。*

推荐维护一张优化对照表，把每一步改动的收益都记下来：

| 优化项 | 修改前表现 | 修改后表现 | 结论 |
|---|---|---|---|
| 关闭全屏实时 blur | waiting for GPU completion 18ms | 下降到 6ms | blur 是主要 GPU 压力来源 |
| item 背景去重 | overdraw 大面积红色 | 降到蓝/绿为主 | 重复背景有效减少 |
| 图片按尺寸加载 | 上传耗时偶发尖刺 | 尖刺减少 | 大图纹理上传压力下降 |

### 3.2 总结

看到 SurfaceFlinger 或消费者侧出现较长的 `waiting for GPU completion xxx`，同时 App `RenderThread` 出现 `dequeueBuffer`、`queueBuffer` 或 buffer 复用受阻时，App 侧最常见的优化入口是降低 GPU 每帧实际工作量，而不是修改 fence 机制本身。

优先排查大面积模糊、复杂阴影、半透明叠层、过度绘制、大图实时处理、复杂自定义绘制、滚动中的重动画，以及 WebView、视频、地图等复杂图层混排。定位方法不是从 trace 正向反查到某个 View，而是走"圈定页面 → 效果开关二分 → 子模块和属性下钻 → 单变量对比 trace"这套曲线定位闭环，逐步收敛到根因。

不砍效果的关键方法：预计算、缓存、降采样、缩小作用区域、减少重复背景、按显示尺寸加载图片、避免动画期间改变高成本属性，并用 trace 对优化前后做闭环验证。最终目标不是让页面"没有效果"，而是让效果从"每帧实时重算"变成"低成本复用"，既保留视觉表现，又缩短 GPU completion 时间，降低 wait fence 对后续 buffer 流转的影响。

## 参考资料

- Android Developers：检查 GPU 渲染速度和过度绘制，https://developer.android.google.cn/topic/performance/rendering/inspect-gpu-rendering?hl=zh-cn
- Android Developers：减少过度绘制，https://developer.android.com/topic/performance/rendering/overdraw?hl=zh-cn
- Android Developers：使用 GPU 渲染模式分析工具进行分析，https://developer.android.com/topic/performance/rendering/profile-gpu?hl=zh-cn
- Android Developers：硬件加速与基于 DisplayList 的绘制模型，https://developer.android.com/develop/ui/views/graphics/hardware-accel
- Android Developers：Canvas API 参考，https://developer.android.com/reference/android/graphics/Canvas
- AOSP：HWUI `SkiaRecordingCanvas`，https://android.googlesource.com/platform/frameworks/base/+/refs/heads/master/libs/hwui/pipeline/skia/SkiaRecordingCanvas.cpp
- AOSP：HWUI `SkiaPipeline`，https://android.googlesource.com/platform/frameworks/base/+/refs/heads/master/libs/hwui/pipeline/skia/SkiaPipeline.cpp
- Skia API：`GrFlushInfo`，https://api.skia.org/structGrFlushInfo.html
- Android Open Source Project：同步框架，https://source.android.google.cn/docs/core/graphics/sync?hl=zh-cn
