```mermaid
flowchart TD
  A[提出变更 /opsx:propose]:::start
  A --> B[生成变更目录 openspec/changes/<变更名>/]
  B --> C[proposal.md：为什么做、改什么、影响面]
  B --> D[specs/：需求与场景（可验收）]
  B --> E[design.md：技术方案与权衡]
  B --> F[tasks.md：实现清单（可勾选）]
  F --> G[执行实现 /opsx:apply]
  G --> H[按 tasks 落地代码与配置]
  H --> I[验证：自测/回归/对照 specs 验收]
  I --> J[归档沉淀 /opsx:archive]
  J --> K[归档到 openspec/changes/archive/<日期-变更名>/]

  class A,B,C,D,E,F,G,H,I,J,K node;
```