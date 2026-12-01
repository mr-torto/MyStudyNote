# Cocos Creator 3.8.7 一个月速通学习提纲

## 适用场景

本提纲面向有编程基础（熟悉至少一门面向对象语言，如 Java、C#、Python 等），但未接触过 Cocos Creator 的开发者。目标是在一个月内，利用业余时间（工作日每天 2-3 小时，周末每天 5-6 小时，合计约 80 小时），达到能够独立上手开发 2D/3D 游戏项目的水平。

Cocos Creator 3.8.7 于 2025 年 8 月正式发布，是 3.x 系列功能最完善的版本，也是 4.x 发布前最后一个大版本。引擎使用 TypeScript 作为脚本语言，组件化架构为核心设计理念。

---

## 学习总时间估算

| 阶段 | 时长 | 工作日 (20天) | 周末 (8天) |
|------|------|--------------|-----------|
| 第一周：入门奠基 | 约 18h | 2h × 5 = 10h | 4h × 2 = 8h |
| 第二周：核心技能 | 约 22h | 2.5h × 5 = 12.5h | 5h × 2 = 10h |
| 第三周：进阶实战 | 约 22h | 2h × 5 = 10h | 6h × 2 = 12h |
| 第四周：综合项目 | 约 18h | 2h × 5 = 10h | 4h × 2 = 8h |
| **合计** | **约 80h** | **42.5h** | **38h** |

---

## 第一周：环境搭建与引擎核心概念（约 18 小时）

### 目标
安装开发环境，熟悉编辑器界面，理解 Cocos Creator 最核心的节点-组件架构，能用 TypeScript 写出简单的交互逻辑。

### 学习内容

**Day 1-2（工作日，约 4h）：环境安装与 Hello World**

理解 Cocos Creator 的定位 —— 它不只是一个编辑器，而是一个从资源管理、场景编辑、脚本开发到构建发布的完整内容创作平台。安装流程分两步：先通过 [Cocos 官网](https://www.cocos.com/creator-download) 下载安装 Cocos Dashboard（版本管理中心），然后在 Dashboard 的"编辑器"标签页中点击安装 Cocos Creator 3.8.7。

推荐在偏好设置中将默认脚本编辑器设为 VS Code，语言切换为中文。安装完成后创建第一个空白项目，了解项目入口文件、assets 目录结构和 scenes 目录的作用。运行 Hello World 示例，理解从编辑器到浏览器预览的完整流程。

**Day 3-4（工作日，约 4h）：编辑器界面与场景操作**

熟悉 Cocos Creator 主界面的六大区域：菜单栏、工具栏、层级管理器（左侧）、场景编辑器（中央）、资源管理器（左下）、属性检查器（右侧）以及底部的控制台和动画编辑器。

学习场景视图的漫游操作（W/S/A/D/Q/E 键控制移动旋转），掌握节点的聚焦和围绕旋转技巧。资源管理器支持拖拽导入外部资源（图片、音频、字体等），所有资源都会生成对应的 .meta 文件记录导入配置。

重点理解场景（Scene）的概念 —— 场景是游戏内容的基本组织单元，一个游戏由多个场景组成（如主菜单、游戏关卡、结算界面），通过 `director.loadScene()` 进行场景切换。

**Day 5（工作日，约 2h）：节点与组件 —— Cocos 的灵魂**

这是整个学习过程中最重要的概念，必须彻底理解后才进入下一周。

在 Cocos Creator 中，游戏世界的一切都是节点（Node）。每个节点默认携带一个 UITransform 组件，除此之外节点本身不包含任何逻辑。所有功能——渲染、动画、物理、脚本——都是通过挂载组件（Component）来实现的。这是标准的 ECS（实体-组件-系统）架构思想。

亲自动手在层级管理器中创建空节点、Sprite 节点、Label 节点、Button 节点，理解父子节点的层级关系和坐标变换（世界坐标 vs 本地坐标）。重点理解两个规则：子节点跟随父节点移动旋转缩放，子节点的渲染顺序默认按层级管理器排列顺序。

**Day 6-7（周末，约 8h）：TypeScript 脚本基础与第一个可交互 Demo**

学习 Cocos Creator 中的 TypeScript 脚本结构。每个脚本继承自 `Component` 基类，拥有 `onLoad()`、`start()`、`update(dt)` 等生命周期回调。理解 `@property` 装饰器的作用 —— 将脚本属性暴露到编辑器的属性检查器中，实现策划与程序的协作。

必学 API 清单：`node.getChildByName()`、`node.getComponent()`、`node.setPosition()`、`node.active` 属性、`director.loadScene()`、`input.on()` 触摸/键盘事件监听。

周末动手实现一个完整的"打砖块"小 Demo，涵盖：创建地面和墙体（Sprite + BoxCollider2D + RigidBody2D）、创建小球并施加初始速度、通过触摸事件控制挡板左右移动、在脚本中监听碰撞回调。这个 Demo 会一次性串联节点、组件、脚本、物理、碰撞五大核心概念。

### 参考资料
- [Cocos Creator 3.8 官方新手入门](https://docs.cocos.com/creator/3.8/manual/zh/getting-started/)
- [Cocos Creator 3.8 编辑器面板介绍](https://docs.cocos.com/creator/3.8/manual/zh/editor/)
- B 站搜索" Cocos Creator 3.8 零基础入门"系列教程
- 官方示例项目：直接在 Dashboard 中通过"新建项目 → 示例项目"获取

---

## 第二周：核心技能体系（约 22 小时）

### 目标
掌握 UI 系统、动画系统和 2D 渲染核心技能，能够独立制作完整游戏界面和动画效果。

### 学习内容

**Day 8-9（工作日，约 5h）：UI 系统全面掌握**

UI 是游戏开发中占比最大的工作内容之一。Cocos Creator 的 UI 系统围绕七大核心组件展开：Sprite（精灵渲染）、Label（文本渲染）、Button（按钮交互）、EditBox（输入框）、Layout（自动布局容器）、ScrollView（滚动视图）、ProgressBar（进度条）。

重点学习多分辨率适配方案。Canvas 节点的 Fit Height / Fit Width 设置决定了画布如何适配不同屏幕尺寸。Widget 组件允许子节点对齐父节点的四边或中心，是实现屏幕适配的核心工具。

理解 Label 的三种溢出模式（Clamp、Shrink、Resize Height），字体资源支持系统字体、位图字体（BMFont）和 TTF 字体。富文本可通过 BBCode 标签实现颜色和大小的内联变化。

**Day 10-11（工作日，约 5h）：动画系统**

Cocos Creator 3.8 的动画系统分为两类：适用于 2D UI 动画的 tween 系统和适用于骨骼动画的 Animation 组件。

tween 系统使用链式 API，例如 `tween(node).to(1, { position: v3(100, 0, 0) }).start()`，极其适合制作按钮弹入、面板滑出、数值变化等 UI 过渡效果。常用缓动函数（easing）包括 sineOut、backOut、elasticOut 等，能大幅提升 UI 交互体验。

Animation 组件用于播放编辑器内创建的 AnimationClip，支持多轨道编辑（位置、旋转、缩放、颜色、SpriteFrame 切换等）。帧事件可以在动画特定帧触发脚本回调，实现音效同步或连招判定等效果。

对于 3D 骨骼动画，Cocos Creator 3.8.7 做了重要优化：预烘焙骨骼动画的同屏数量平均提升 57.85%，最高达 124.49%。导入流程为：从建模软件导出 FBX/glTF 模型 → 拖入 Cocos Creator → 配置 Animation Clip → 挂载 Animation 或 SkeletalAnimation 组件播放。

**Day 12-13（周末，约 12h）：综合练习 —— 制作一个完整小游戏**

本周末完成一个完整的 2D 休闲游戏（推荐"消消乐"或"2048"），涵盖以下技能点：

设定游戏入口场景（MainScene）和游戏场景（GameScene），实现场景间切换。搭建游戏主界面（标题、开始按钮、分数显示、倒计时），使用 tween 制作界面过渡动画。编写核心游戏逻辑脚本（数据模型、匹配算法、得分计算），使用 Layout + Prefab 动态生成游戏元素。添加音效（按钮点击音、消除音、胜利/失败音），使用 `audioController.play()` API。实现游戏结束弹窗（结算面板 + 重新开始按钮），使用 Widget 适配不同屏幕。

做完后使用 Cocos Creator 的构建面板（菜单栏 → 项目 → 构建发布），选择 Web Mobile 平台预览完整的构建产物。

### 参考资料
- [Cocos Creator 3.8 UI 系统文档](https://docs.cocos.com/creator/3.8/manual/zh/ui-system/)
- [Cocos Creator 3.8 动画系统文档](https://docs.cocos.com/creator/3.8/manual/zh/animation/)
- [Cocos Creator 3.8 tween 缓动系统](https://docs.cocos.com/creator/3.8/manual/zh/tween/)
- [2048 项目完整源码示例](https://blog.csdn.net/StevenKyleLee/article/details/132351145)

---

## 第三周：进阶功能与工程化（约 22 小时）

### 目标
掌握物理系统、资源管理、网络通信、数据持久化等进阶能力，理解项目工程化结构和性能优化方向。

### 学习内容

**Day 14-15（工作日，约 5h）：物理系统与碰撞检测**

Cocos Creator 3.8 内置 Box2D 物理引擎（2D）和 Bullet/Cannon 物理引擎（3D）。2D 物理的核心组件包括 RigidBody2D（刚体，决定物体是否受物理引擎控制）、BoxCollider2D / CircleCollider2D / PolygonCollider2D（碰撞器，定义碰撞形状）。

碰撞检测有两种回调方式。一是通过脚本中重写 `onBeginContact()`、`onEndContact()` 方法监听碰撞事件（需要脚本节点同时挂载 Collider 和 RigidBody，且 RigidBody 的 EnabledContactListener 设为 true）。二是通过 `Contact2DType.BEGIN_CONTACT` 等事件系统注册全局回调。

物理分组（Physics Group）通过项目设置中的碰撞矩阵进行配置，控制哪些物体之间会发生碰撞检测，适合做子弹-敌人、玩家-道具等分层碰撞逻辑。

**Day 16-17（工作日，约 5h）：资源管理与动态加载**

这是从 Demo 级项目走向商业化项目的关键门槛。

理解 Cocos Creator 的资源管理架构：Asset Manager 是 v2.4 引入的新一代资源管理器，所有资源的加载、查找、缓存、释放都通过它完成。资源加载分为静态引用（编辑器中拖拽绑定）和动态加载（运行时通过代码加载），实际项目中大量使用的是后者。

Asset Bundle 是资源模块化工具，允许将资源按需分块。开发阶段的典型用法是将核心资源放在 resources 文件夹（默认 bundle），大型资源拆分为独立 bundle（如 level1、level2、common），运行时按需加载，减少首包体积和启动时间。核心 API：`assetManager.loadBundle()` 加载 bundle，`bundle.load()` 加载 bundle 内的资源，`bundle.loadScene()` 加载 bundle 内的场景。

**Day 18-19（周末，约 12h）：网络通信与数据持久化**

HTTP 请求使用 `XMLHttpRequest` 或 `fetch` API 与后端通信，处理 JSON 数据格式的请求响应，需要处理超时、重试和错误状态。

WebSocket 用于实时多人游戏或需要低延迟双向通信的场景，学习连接建立、消息收发、断线重连的完整流程。

本地数据持久化使用 `sys.localStorage.setItem()` / `getItem()` 存储键值对（微信小游戏平台使用 `wx.setStorageSync`），适合保存游戏进度、用户设置、最高分等数据。更复杂的数据可以用 JSON.stringify/parse 序列化后存储。

本周末选做一个联网功能的小 Demo：实现简单的排行榜系统（HTTP GET 获取排行数据 + UI 列表展示 + POST 提交分数），或实现一个简单的聊天室（WebSocket 实时消息 + ScrollView 消息列表 + EditBox 输入）。

**3.8.7 新特性补充学习（穿插在本周）**

Cocos Creator 3.8.7 的多场景/Prefab 编辑功能允许在偏好设置中开启后同时编辑多个场景和 Prefab，适合做 UI 联动调整。新增的 Sorting2D 组件允许在不改变节点层级顺序的前提下控制 2D 渲染排序，通过 Sorting Layer 和 Sorting Order 实现复杂排布。脚本组件标记（节点树上的 TS 标记）方便多人协作时快速识别脚本挂载情况。

### 参考资料
- [Cocos Creator 3.8 物理系统文档](https://docs.cocos.com/creator/3.8/manual/zh/physics-2d/)
- [Cocos Creator 3.8 Asset Manager 文档](https://docs.cocos.com/creator/3.8/manual/zh/asset/asset-manager.html)
- [Cocos Creator 3.8 Asset Bundle 文档](https://docs.cocos.com/creator/3.8/manual/zh/asset/bundle.html)
- [Cocos Creator 3.8.7 新特性详解](https://forum.cocos.org/t/topic/170142)
- [Cocos Creator 3.8 网络接口文档](https://docs.cocos.com/creator/3.8/manual/zh/advanced-topics/networking.html)

---

## 第四周：项目实战与发布（约 18 小时）

### 目标
独立完成一个完整项目从设计到构建发布的闭环，建立项目开发信心的同时，梳理常用调试技巧和性能优化方法。

### 学习内容

**Day 20-23（工作日 + 周末前半，约 12h）：综合实战项目**

选择一个适中的项目类型作为毕业项目，推荐以下方向（按难度递增）：

推荐项目一：**2048 数字合成游戏**。覆盖网格数据模型、滑动逻辑与合并算法、分数系统、随机生成逻辑、tween 动画过渡、历史记录与撤销功能。这个项目代码量适中、逻辑清晰，非常适合检验前三周的学习成果。

推荐项目二：**飞机大战 / 弹幕射击游戏**。覆盖玩家飞机控制（键盘/触摸）、子弹生成与对象池、敌机波次管理系统、碰撞检测与血量、道具掉落、分数与关卡、对象池模式优化（NodePool）。对象池是游戏性能优化的基础模式，需要重点掌握。

推荐项目三：**背包与合成系统（类似"超级解压馆"）**。覆盖 ScrollView + Grid Layout 实现物品网格、拖拽交换逻辑、合成规则配置（ScriptableObject 模式）、货币系统、动画特效。

开发过程中强制自己做以下事情：使用 TypeScript 严格模式编写所有脚本（不要用 `any` 类型偷懒）；将数据模型和 UI 展示逻辑分离到不同脚本；为每个 Prefab 写好注释和命名规范。

**Day 24-26（周末后半 + 工作日，约 6h）：构建发布与调试优化**

学习构建发布流程：菜单栏 → 项目 → 构建发布，选择目标平台。常用构建平台包括 Web Mobile（H5 游戏，拖入浏览器运行）、微信小游戏（需配置微信开发者工具路径和 AppID）、抖音小游戏（3.8.7 支持引擎分离）、Android / iOS（需配置原生开发环境）。

微信小游戏构建需要特别关注：AppID 配置、分包加载策略（主包限制 4MB，超出部分放入分包）、资源服务器地址配置。3.8.7 的 Asset Bundle 天然支持分包，只需勾选"配置为远程包"即可。

调试方面，学习使用 Chrome DevTools 连调（重点：Sources 面板断点调试、Console 面板查看日志、Memory 面板排查内存泄漏）。Cocos Creator 内置 Profiler 面板可以实时查看 FPS、Draw Call 数量、渲染耗时、脚本耗时。3.8.7 优化了 Profiler 的背景色为浅色，并新增了 `setBackgroundColor` 和 `setFontColor` 接口。

性能优化清单：合并 Draw Call（使用自动图集 Auto Atlas，减少纹理切换）；对象池替代频繁 create/destroy；避免在 update 中使用 `getComponent()` 和 `find()`（缓存引用）；关闭不可见节点的 update（设置 active 或使用 Schedule 控制更新频率）；控制 Label 的 String 更新频率（避免每帧刷新中文文本）。

### 参考资料
- [Cocos Creator 3.8 构建发布文档](https://docs.cocos.com/creator/3.8/manual/zh/editor/publish/)
- [Cocos Creator 3.8 发布到微信小游戏](https://docs.cocos.com/creator/3.8/manual/zh/editor/publish/publish-wechatgame.html)
- [Cocos Creator 3.8 小游戏分包](https://docs.cocos.com/creator/3.8/manual/zh/editor/publish/subpackage.html)
- [Cocos Creator 3.8 优化指南](https://docs.cocos.com/creator/3.8/manual/zh/advanced-topics/optimization.html)
- [Cocos Creator 3.8 调试与性能分析](https://docs.cocos.com/creator/3.8/manual/zh/editor/debug/)

---

## 学习资源汇总

### 官方资源（必读）
- [Cocos Creator 3.8 用户手册](https://docs.cocos.com/creator/3.8/manual/zh/)：最权威的参考资料，遇到任何 API 问题优先查阅
- [Cocos Creator 3.8 API 文档](https://docs.cocos.com/creator/3.8/api/zh/)：TypeScript API 完整定义
- [Cocos Creator 3.8 示例与教程](https://docs.cocos.com/creator/3.8/manual/zh/cases-and-tutorials/)：官方 GitHub 示例项目
- [Cocos 中文社区论坛](https://forum.cocos.org/)：遇到 Bug 或疑难问题时的第一求助地

### 视频教程
- B 站搜索" Cocos Creator 3.8 零基础入门"：适合前两周跟随学习
- B 站"手把手从零架构一个游戏（Cocos 3.8）"系列：前腾讯开发专家授课，从架构层面讲解
- B 站"超级解压管 Cocos Creator 3.8 实战教学"：休闲合成游戏完整案例

### 实战项目参考
- [Cocos Creator 3.8 2048 完整实现](https://blog.csdn.net/StevenKyleLee/article/details/132351145)
- [Cocos Creator 3.8 小游戏开发全流程指南](https://bsheepcoder.github.io/2026/06/24/game-dev-cocos-creator-guide/)
- [Cocos Creator 组件化架构优化策略](https://raybyte.cn/post/2026/6/28/2943c9af)

---

## 关键提醒

**优先掌握 2D，3D 按需学习。** Cocos Creator 在 2D 领域有深厚积累，国内绝大多数 Cocos 项目都是 2D 游戏（特别是微信小游戏）。3D 能力如 PBR 材质、光照系统、粒子系统等在第一阶段学习中可以暂时跳过，等有实际需求时再针对性学习。

**动手为主，文档为辅。** 游戏开发本质是工程实践，看 10 遍文档不如动手写 1 遍代码。每周的 Demo 任务是必须完成的，不要跳过。遇到不会的 API，直接查官方 API 文档比搜索博客更高效。

**遇到问题先查 Forum。** Cocos 中文社区论坛（forum.cocos.org）有大量开发者分享的踩坑经验，90% 的常见问题都能在论坛找到答案。搜索时加上 "3.8" 限定版本号。

**TypeScript 基础要扎实。** 如果你是 JavaScript 开发者转过来，建议花半天时间过一遍 TypeScript 的类型系统（interface、泛型、枚举、类型推导），这对理解 Cocos 的 API 设计至关重要。如果已熟悉 Java 或 C#，TypeScript 的学习成本很低。

**关注 3.8.7 独有的特性。** 多场景编辑、Sorting2D 排序组件、Vue-Element-UI 扩展模板、Profiler 新接口、抖音引擎分离、鸿蒙 PC 鼠标键盘支持等，这些都是 3.8.7 版本独有的功能，在查阅资料时注意区分版本，避免找到基于旧版本的过时方案。
