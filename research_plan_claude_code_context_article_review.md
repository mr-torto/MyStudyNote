# Claude Code 上下文超限文章审查优化计划

## 任务判断

这是一个深度优先的技术文章审查任务。目标不是继续扩写，而是从技术准确性、证据完整性、结构可读性和案例一致性四个角度审查现有文章，并直接形成可发布稿。

## 审查重点

1. 核查 Claude Code 官方文档中关于上下文窗口、自动压缩、`/compact`、CLAUDE.md、Sub-agent、Agent Skills、MCP 工具定义的最新说明。
2. 核查“对话轮次越多一定越来越慢”“注意力成本 O(n²)”“每次请求全量重发历史”等表述的准确边界，区分 API 计费 token、提示缓存、KV cache、prefill 与 decode。
3. 核查 `context: fork`、`output_schema`、Sub-agent 结果通过工具结果回传等机制是否属于 Claude Code、Claude Agent SDK 或其他产品，避免混用概念。
4. 审查 Android 应用性能案例是否自洽，修正 `systrace`、Perfetto、`onBindViewHolder`、Gson、Gradle 测试命令等细节。
5. 审查图表：删除没有实验条件支撑的“55%”“30%”伪精确数据，改为明确标注的示意图或补齐测量口径；确保图表结论与正文一致。
6. 删除重复、戏剧化和 AI 味句式，统一“上下文”中文术语，缩短长段，补充读者能执行的操作流程与边界。

## 信息检索方案

官方来源优先搜索 2025-01-01 至 2026-08-20 的 Claude Code、Anthropic Engineering、Claude Agent SDK 文档。关键词包括：`Claude Code context window auto compact /compact subagents tool result Agent Skills progressive disclosure MCP context cost prompt caching`。

微信公众号检索必须使用 `wechat-article-search`，时间范围设为 2025-01-01 至 2026-08-20。关键词包括：`Claude Code 上下文 压缩`、`Claude Code Subagent`、`Claude Code token 消耗`。公众号文章只用于发现中文读者常见疑问和表达方式，不作为关键机制的唯一证据；关键事实必须回到官方文档或原始技术资料交叉验证。

## 并行任务

研究代理 A：核查 Claude Code 上下文、压缩、CLAUDE.md、提示缓存与计费机制。

研究代理 B：核查 Sub-agent、Agent Skills、`context: fork`、工具结果回传的产品边界。

研究代理 C：从技术写作和 Android 案例角度审查全文，列出事实问题、逻辑跳跃、重复和无证据数据。

主代理：汇总证据、判断冲突、修改文章与图表生成脚本、重新生成图片，最终校对全文。

## 预期产出

1. 优化后的原文章文件。
2. 与正文一致、标注“机制示意”或具备测量口径的图表。
3. 一份简短审查说明，列出主要修正项、仍需作者确认的一手数据以及最终文件路径。
