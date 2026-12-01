# 配图清单与使用边界（Android 11 / API 30 基线）

正文以 `android-11.0.0_r1` 为基线。以下清晰区分**当前正文已引用配图**与**历史保留/未引用素材**，便于公众号与技术平台排版。

## 一、正文当前引用配图（共 6 张）

| 编号 | 文件名 | 正文位置 | 类型与说明 |
|---|---|---|---|
| 图 1 | `trace-app-gpu-completion-tracks.png` | 1.1 节 | 真机 Perfetto 截图：演示 RenderThread 与 `GPU completion` 分属两条线程轨道（含 Expected / Actual Timeline，正文图注已声明跨版本边界，仅用于线程位置识别） |
| 图 2 | `fig-rt-fence-timeline.png` | 1.2 节 | 高清机制时序图：Android 11 EGL 生产节流与 `FenceMonitor` 跨线程时序（解释当前帧 `queueBuffer` 等上一笔 `acquireFence` 的源码机制） |
| 图 3 | `trace-rt-dequeue-queue-buffer.png` | 1.2 节 | 真机 Perfetto 截图：展示 RenderThread 的 `eglSwapBuffers` → `queueBuffer` → `waitForever` 与相邻帧 `dequeueBuffer`，以及 `GPU` / `HWC` 监测轨道（正文图注已声明 `BufferTX` / `VRI` 跨版本边界） |
| 图 4 | `fig-app-vs-sf-gpu-completion.png` | 1.3 节 | 高清架构对照图：App 侧与 SurfaceFlinger 侧 `GPU completion` 归属与排查方向对照 |
| 图 5 | `fig-canvas-to-gpu-pipeline.png` | 2.1 节 | 高清渲染链路图：Android 11 HWUI Skia OpenGL 渲染链路与 `flush commands` 打点边界（替代原 ASCII 文本块） |
| 图 6 | `fig-locate-methodology-v2.png` | 3.2 节 | 高清定位闭环图：单变量效果开关收敛与 A/B/A 复测闭环（替代公众号不原生渲染的 Mermaid 代码块及已截断的旧图） |

## 二、历史保留 / 未引用素材（请勿直接当作正文技术证据）

- `case-locate-methodology.png` / `gen_methodology.py`：旧版定位流程图（将等待直接视为“已确认卡 GPU”，且底部节点被截断），已被 `fig-locate-methodology-v2.png` 替代。
- `trace-sf-waiting-gpu-completion.png`：旧版合成示意图，存在技术误差（将 `waiting for GPU completion N` 中的编号误写为 `22ms`，且将等待画在 SF 主线程），不建议复用。
- `trace-frametimeline-jank.png`、`trace-before-after-comparison.png`、`trace-perfetto-key-tracks-overview.png`：涉及 Android 12+ FrameTimeline，不适用于原生 Android 11 验收说明。
- `case-feed-scroll-trace.png`、`case-dialog-blur-trace.png`、`case-video-overlay-trace.png`：旧版示意对比图，缺少对应原始 trace、机型与实验记录，不作为实测结论引用。
- `debug-gpu-overdraw.png`、`profile-gpu-rendering.png`：旧版 matplotlib 示意占位图，如需在 4.4 / 5 节展示调试效果，建议替换为真实 Android 11 设备截图。
- 根目录旧封面图 `封面图.png`、`封面图v2.png`：存在 AI 生成中文乱码与截断，建议替换为新版极简技术封面图。
