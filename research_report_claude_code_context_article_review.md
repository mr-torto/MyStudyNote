# Claude Code 上下文超限文章审查报告

## Executive Summary

原稿的四层解决思路成立，但存在把机制示意写成实测结果、把标准注意力理论复杂度直接等同于 Claude Code 实际延迟、压缩示例与正文无关、Sub-agent 通信链路缺失等问题。优化稿已移除未经测量的 `55%`、`30%`、`100 倍`等数字，将四张图统一改为机制示意，并补充 `/context`、带目标的 `/compact`、Sub-agent 工具结果回传、共享文件系统边界和 `context: fork` 的产品范围。

## 主要审查结论

原稿关于上下文来源、自动压缩、Sub-agent 隔离、Skills 渐进式披露和长任务 harness 的总体方向与官方资料一致。不过，Claude Code 为每轮构造的是当前需要的上下文，不应描述为第 100 轮必然逐字看到前 99 轮全部内容；官方机制侧重压缩而不是简单截断最早消息。提示缓存也意味着“请求中仍包含历史”不等于服务端每次都对稳定前缀进行完整重算。

标准全局 self-attention 存在关于序列长度的二次项，但不能据此断言对话轮次增加十倍会让 Claude Code 延迟、费用或总算力增加一百倍。实际表现还受自动压缩、提示缓存、模型实现、单轮工具输出大小和网络状态影响。优化稿因此删除了该推导，只保留“输入更长通常需要处理更多 token，并增加信息干扰和压缩概率”的有边界结论。

Sub-agent 确实使用独立上下文，并将最终响应返回主 Agent。优化稿进一步说明：结果从主 Agent 视角属于 Agent 工具调用的返回结果，可在工具消息语义上理解为 tool result；但不应把内部序列化格式写成长期产品契约。上下文隔离也不等于文件隔离，Sub-agent 默认可通过授权工具访问同一工作目录，并行写入需要 worktree 或其他协调措施。

`context: fork` 是 Claude Code 对 Skill frontmatter 提供的产品级扩展，但不是现行开放 Agent Skills 核心规范字段。原稿相关内容已补充这一适用边界。Claude Code Sub-agent frontmatter 没有官方 `output_schema` 字段，因此优化稿没有建议读者使用该配置。

## 内容与图表修正

原稿的 `55%` 上下文构成、治理后降至 `30%`、主线程 `8ms → 22ms`等数字没有版本、设备、任务输入、token 统计口径或 trace 条件，不能作为实测结果发布。四张图已重新生成：上下文来源图不再显示占比；增长图改为不同管理方式的相对机制示意；四层方案图修正了层级说明；原来的 `100% → 30%` 柱状图改为 Sub-agent 结果回传链路图。

Android 案例已统一使用 Perfetto trace、主线程 JSON 解析、Gradle 模块任务和相同测试场景对比。静态代码扫描无法证明运行时线程，相关 Sub-agent 提示已要求把无法确认的调用标记为“需要运行时验证”。初始化脚本增加 `set -euo pipefail`，避免命令失败后仍输出环境完成。

文章结构从“戏剧化经历 + 结论先行”改为“常见场景 → 上下文来源 → 四层全景图 → 分层落地 → Android 工作流 → 检查清单”。同时删除与压缩无关的 `PostToolUse echo` Hook 示例，增加 `/context` 和带保留目标的 `/compact` 示例。

## 限制

公众号检索按 2025-01-01 至 2026-08-20 的时间范围执行，但本机 SSL 证书校验失败，未获得可用结果，因此最终事实判断没有使用公众号二手材料。文章中的 Android 场景仍是工作流示例，不代表特定项目的性能基准。若后续希望加入真实收益数据，需要补充 Claude Code 版本与模型、会话导出或 `/context` 记录，以及 Android 设备、构建类型、trace 配置、测试路径和重复次数。

## Conclusion

优化后的文章保留了原稿最有价值的四层框架，同时移除了会削弱可信度的伪精确数据和过度推导。当前版本可作为机制与工程方法文章使用；若要升级为“实战复盘”，还需补充可公开的一手会话与性能测量证据。

## References

1. [Anthropic — Effective harnesses for long-running agents](https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents)
2. [Claude Code Docs — Manage Claude's memory](https://code.claude.com/docs/en/memory)
3. [Claude Code Docs — Create custom subagents](https://code.claude.com/docs/en/sub-agents)
4. [Claude Code Docs — Extend Claude with skills](https://code.claude.com/docs/en/skills)
5. [Agent Skills Specification](https://agentskills.io/specification)
6. [Claude Platform Docs — Prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
7. [Attention Is All You Need](https://arxiv.org/abs/1706.03762)
