# Android HWUI 绘制指令映射研究计划

## 目标

为现有性能优化文章补充一节：解释应用层 `Canvas.drawXxx()` 经 `RecordingCanvas`、`RenderNode/DisplayList`、RenderThread、Skia 到 GPU 命令的转换链路，并整理常见绘制原语的候选对应关系。重点说明这种关系通常不是一对一，不能仅凭 `flush commands` 唯一反查具体 `View`。

## 查询类型与方法

本任务属于深度优先查询，需要从 API 语义、AOSP/HWUI 实现、Skia/GPU 后端和性能诊断边界四个角度交叉核验。对比三种方法：仅按 API 名称直译、按 AOSP 调用链追踪、按 trace/GPU 指令现象反推。采用“AOSP 调用链为主、官方文档与 trace 现象交叉验证”的方法，避免制造虚假的一对一映射。

## 并行研究任务

1. 核验 Android 硬件加速绘制链路，以及 `Canvas.drawXxx()` 到 DisplayList/RenderNode、RenderThread、Skia 的阶段边界。
2. 核验常用绘制方法，包括 `drawRect`、`drawRoundRect`、`drawPath`、`drawBitmap`、`drawText`、`clipPath`、`saveLayer`、渐变、阴影和模糊的底层候选操作及性能含义。
3. 核验映射限制，包括批处理、合并、拆分、裁剪优化、离屏层、OpenGL ES/Vulkan 后端差异与 Android 版本差异。
4. 使用微信公众号文章检索补充中文工程实践；关键词为“Android RenderThread flush commands Canvas draw Skia HWUI”“Android HWUI DisplayList RenderNode 绘制指令”，时间范围为 2024-01-01 至 2026-07-19。公众号结果只用于补充定位经验，关键事实必须由 Android 官方文档、AOSP 或 Skia 官方资料复核。

## 预期输出

在原文第一章“等待点不保留 View 语义”之后新增小节，包含：完整转换链路、常见对应关系表、两段代码到指令族的示例、实战使用方法和边界说明；同步更新目录和参考资料。完成后检查 Markdown 结构、术语一致性及技术表述。