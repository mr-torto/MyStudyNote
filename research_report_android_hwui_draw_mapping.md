# Android HWUI：`Canvas.drawXxx()` 与 `flush commands` 映射研究报告

## 摘要

应用层 `Canvas.drawXxx()` 与 RenderThread 的 `flush commands` 之间只能建立候选关系，不能建立稳定的一对一映射。硬件加速模式下，绘制操作先被录制到 `RenderNode` 的 DisplayList，再由 RenderThread 重放并交给 Skia；Skia 可能对操作进行裁剪、合并、拆分和离屏处理，最终再通过 OpenGL ES 或 Vulkan 后端提交 GPU 工作。

## 核心链路

典型链路为：`View.draw()/onDraw()` → `Canvas.drawXxx()` → `RecordingCanvas` → `RenderNode/DisplayList` → RenderThread 重放 → Skia 绘制原语 → flush/submit → GPU。`flush commands` 表示批量提交积累的 GPU 工作，不表示某个具体 `View` 或某一次 `drawXxx()`。

## 映射结论

`drawRect/drawRoundRect/drawCircle` 主要对应几何覆盖和片元填充；`drawPath` 可能引入曲线细分、覆盖计算、模板或 mask；`drawBitmap/drawImage` 主要涉及纹理准备、采样、缩放与混合；`drawText` 涉及 glyph run、glyph atlas、字形栅格化或上传；`clipPath` 可能使用 stencil 或 coverage mask；`saveLayer`、模糊、阴影通常会增加中间纹理和额外渲染 pass。

映射不固定的原因包括：一个应用层操作可能拆成多个 GPU pass；多个操作可能被批处理为一批命令；落在裁剪区外或无效的操作可能被跳过；DisplayList 可被复用；Android、Skia、GPU、OpenGL ES/Vulkan 和厂商驱动版本会改变最终命令形态。

## 诊断建议

分析时应先按 API 和视觉效果建立候选 workload，再通过效果开关、模块二分和单变量 trace 对比验证因果。Perfetto 自定义 trace 可以建立业务绘制与 RenderThread 活动的时间相关性，但不能自动穿透 Skia 和驱动，把 GPU 命令严格归属到某个 `View` 的某一行代码。

## 结论

正确方法不是尝试从 `flush commands` 直接反查某个 `Canvas.drawXxx()`，而是使用“应用 API → Skia 指令族 → GPU 工作类型”的候选映射缩小范围，再通过实验完成归因。该结论和详细映射表已写入目标性能优化文章。

## References

1. [Android Developers - Hardware acceleration](https://developer.android.com/develop/ui/views/graphics/hardware-accel)
2. [Android Developers - Canvas API](https://developer.android.com/reference/android/graphics/Canvas)
3. [AOSP - SkiaRecordingCanvas](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/master/libs/hwui/pipeline/skia/SkiaRecordingCanvas.cpp)
4. [AOSP - SkiaPipeline](https://android.googlesource.com/platform/frameworks/base/+/refs/heads/master/libs/hwui/pipeline/skia/SkiaPipeline.cpp)
5. [Skia API - GrFlushInfo](https://api.skia.org/structGrFlushInfo.html)
6. [AOSP - Synchronization framework](https://source.android.google.cn/docs/core/graphics/sync?hl=zh-cn)
