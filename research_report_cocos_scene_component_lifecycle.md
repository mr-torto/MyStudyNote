# Cocos Creator 3.8.7：场景搭建技巧与组件生命周期

## 摘要

Cocos Creator 的场景不是“把所有节点摆到画面上”这么简单，而应当同时承担视觉分层、业务边界和资源边界的组织职责。实际项目中，建议按“场景负责流程、Prefab 负责复用、组件负责行为、管理器负责跨场景服务”来拆分。

组件生命周期的主流程可以记成：创建并加载时执行 `onLoad → onEnable → start`，运行期间每帧执行 `update → lateUpdate`，临时停用执行 `onDisable`，恢复启用再次执行 `onEnable`，最终销毁执行 `onDisable → onDestroy`。其中 `onLoad`、`start` 和 `onDestroy` 通常只执行一次，`onEnable` 与 `onDisable` 可以反复执行。

## 一、场景搭建的核心思路

### 1. 场景、Prefab、组件分别负责什么

场景（Scene）应对应一个完整的游戏流程或工作空间，例如 `Boot`、`Login`、`Lobby`、`Battle`，而不是给每个小弹窗都建一个场景。场景切换通常会销毁旧场景，因此它天然适合划分资源和流程边界。

Prefab（预制体）负责可复用的对象结构，例如玩家、敌人、子弹、商品条目、设置弹窗和通用按钮。相同结构如果需要出现两次以上，通常就值得做成 Prefab。Prefab 应暴露少量明确的初始化接口，避免外部脚本深入查找其内部节点。

组件（Component）负责单一行为。例如 `PlayerMovement` 只处理移动，`PlayerHealth` 只处理生命值，`PlayerView` 只处理动画和显示。不建议把输入、网络、存档、战斗和 UI 全部塞入一个数千行的 `GameManager`。

### 2. 推荐的场景节点结构

以“大厅进入关卡”为例，可以按职责组织为：

```text
LobbyScene
├── WorldRoot                  世界或非 UI 内容
│   ├── Background
│   └── CharacterPreview
├── Canvas                     屏幕 UI 根节点
│   ├── BgLayer                背景层
│   ├── ContentLayer           页面主体层
│   │   ├── TopBar
│   │   ├── LevelList
│   │   └── BottomBar
│   ├── PopupLayer             弹窗层
│   ├── ToastLayer             提示层
│   └── GuideLayer             引导层
├── AudioRoot                  当前场景音效节点
└── LogicRoot                  不参与显示的业务组件
    └── LobbyController
```

这种结构的好处是渲染顺序清晰。UI 节点通常按照层级管理器中从上到下的顺序绘制，后绘制节点可能遮挡前面的节点，因此 `PopupLayer`、`ToastLayer` 和 `GuideLayer` 应位于普通内容之后。不要依靠随意调整兄弟节点顺序来修复长期的层级问题，应预先定义固定的 UI Layer。

### 3. 节点树搭建技巧

节点命名应表达职责，例如 `StartButton`、`ScoreLabel`、`EnemyRoot`，不要使用大量 `Node001`、`Sprite2`。同一类动态对象应集中放入容器，例如所有敌人放在 `EnemyRoot`，所有子弹放在 `BulletRoot`，方便批量清理和统计。

父子关系既是组织关系，也是 Transform 变换关系。子节点会继承父节点的位置、旋转和缩放，因此纯粹为了分类的父节点应尽量保持位置为零、旋转为零、缩放为一。否则移动父节点或修改父节点缩放时，容易出现难以定位的坐标问题。

不要创建过深的节点树，也不要添加大量没有实际意义的空节点。层级过深会增加理解成本，节点过多也会影响场景加载和遍历效率。推荐层级深度尽量控制在 4～6 层，复杂对象内部再通过 Prefab 封装。

### 4. UI 适配技巧

`Canvas` 是 UI 的根。项目开始时先统一设计分辨率和适配策略，再开始摆 UI，避免完成页面后返工。常见做法是选定设计稿分辨率，例如竖屏 `750 × 1334` 或横屏 `1920 × 1080`，并根据产品要求配置 Fit Width、Fit Height。

`Widget` 用来把节点约束到父节点或指定目标。顶部栏通常使用 `Top + Left + Right`，底部栏使用 `Bottom + Left + Right`，角落按钮使用对应的两个边，例如右下角按钮使用 `Right + Bottom`，居中弹窗使用 `HorizontalCenter + VerticalCenter`。

同时勾选 `Left + Right` 会控制节点宽度，同时勾选 `Top + Bottom` 会控制节点高度。全屏遮罩可以四边都设为零。需要拉伸的带边框图片应使用九宫格 Sprite，避免圆角和边框变形。

`Widget` 的 `ALWAYS` 模式会持续重新计算约束，脚本或动画修改位置、宽高后，结果可能被覆盖。需要用 tween 移动弹窗时，更稳妥的做法是让 Widget 约束弹窗的外层容器，动画只移动内层节点，或者将 Widget 设为 `ONCE`。

### 5. 脚本的挂载技巧

页面总控脚本宜挂在稳定、语义明确的节点上，例如 `LogicRoot/LobbyController`，不要随手挂在背景图片或按钮上。按钮、角色等局部行为则挂在对象自身或其 Prefab 根节点上。

编辑器中需要绑定的节点和组件使用 `@property` 明确暴露。项目代码不应到处使用路径字符串执行 `find("Canvas/Content/...")`，因为调整节点树后路径会失效。对固定依赖优先使用编辑器拖拽绑定；对动态对象使用 Prefab 实例化后传参。

### 6. 跨场景对象的处理

音乐、网络连接、全局配置等服务可能需要跨场景保留，可以使用常驻节点，但数量应尽量少。常驻节点不应直接保存当前场景中的节点引用，否则切换场景后引用可能已经失效。场景切换完成后，应由新场景重新向全局服务注册需要的回调或数据。

## 二、组件生命周期执行流程

### 1. 主流程

```text
组件首次进入已激活的场景
          │
          ▼
       onLoad()
          │
          ▼
      onEnable()
          │
          ▼
        start()             仅在首次 update 前调用一次
          │
          ▼
   ┌─ 每一帧循环 ────────────────┐
   │ update(deltaTime)           │
   │ lateUpdate(deltaTime)       │
   └─────────────────────────────┘
          │
          ├── 节点设为 inactive 或组件 enabled=false
          │                   ▼
          │              onDisable()
          │                   │
          │              再次激活/启用
          │                   ▼
          │              onEnable()
          │                   │
          │            继续逐帧更新
          │
          └── 销毁节点或组件
                              ▼
                    onDisable()（若此前启用）
                              │
                              ▼
                         onDestroy()
```

### 2. 生命周期函数对照

| 回调 | 调用时机 | 调用次数 | 典型用途 |
|---|---|---:|---|
| `onLoad()` | 组件首次加载、节点处于激活层级时 | 一次 | 获取固定组件引用、初始化内部数据、建立不依赖其他组件 `start` 的基础状态 |
| `onEnable()` | 组件和节点变为有效时 | 多次 | 注册输入、全局事件、网络消息；启动只应在有效期工作的逻辑 |
| `start()` | 第一次 `update` 之前 | 一次 | 依赖其他组件已完成 `onLoad` 的初始化、进入页面后的首次业务启动 |
| `update(dt)` | 每帧更新阶段 | 每帧 | 输入驱动、移动、倒计时、普通游戏逻辑 |
| `lateUpdate(dt)` | 本帧所有 `update` 之后 | 每帧 | 相机跟随、最终位置修正、依赖其他对象本帧更新结果的逻辑 |
| `onDisable()` | 组件失效或节点退出激活层级时 | 多次 | 注销在 `onEnable` 注册的事件、暂停有效期逻辑 |
| `onDestroy()` | 组件或节点真正销毁前 | 一次 | 释放最终资源、清理不会因停用而解除的外部引用 |

`onLoad` 与 `start` 的关键区别是：`onLoad` 更接近组件自身的构造和基础初始化；`start` 在第一次更新前调用，适合执行需要其他组件已经完成 `onLoad` 的初始化。不要把必须立即可用的数据拖到 `start` 才初始化，否则其他组件在自己的 `onLoad` 中读取它时可能得到空值。

`onEnable` 与 `start` 的关键区别是：`start` 通常只执行一次，而 `onEnable` 每次从无效变为有效都会调用。对象池中的对象会反复启用和停用，所以每次复用都需要重置的状态应放在 `onEnable` 或自定义 `reuse/init` 方法中，不能只放在 `start`。

## 三、完整示例：玩家组件从进入场景到销毁

下面用 `PlayerController` 演示初始化、事件监听、更新、暂停、恢复和销毁。

```ts
import { _decorator, Component, input, Input, EventKeyboard, KeyCode } from 'cc';

const { ccclass } = _decorator;

@ccclass('PlayerController')
export class PlayerController extends Component {
    private moveDirection = 0;

    onLoad() {
        console.log('1. onLoad：缓存组件并初始化永久数据');
        this.moveDirection = 0;
    }

    onEnable() {
        console.log('2. onEnable：注册本次有效期的事件');
        input.on(Input.EventType.KEY_DOWN, this.onKeyDown, this);
        input.on(Input.EventType.KEY_UP, this.onKeyUp, this);
    }

    start() {
        console.log('3. start：其他组件已完成 onLoad，开始首次业务逻辑');
    }

    update(deltaTime: number) {
        const position = this.node.position;
        this.node.setPosition(
            position.x + this.moveDirection * 300 * deltaTime,
            position.y,
            position.z,
        );
    }

    lateUpdate() {
        // 适合让相机在玩家移动完成后跟随，或执行边界修正。
    }

    onDisable() {
        console.log('4. onDisable：注销本次有效期的事件');
        input.off(Input.EventType.KEY_DOWN, this.onKeyDown, this);
        input.off(Input.EventType.KEY_UP, this.onKeyUp, this);
    }

    onDestroy() {
        console.log('5. onDestroy：执行最终清理');
    }

    private onKeyDown(event: EventKeyboard) {
        if (event.keyCode === KeyCode.ARROW_LEFT) this.moveDirection = -1;
        if (event.keyCode === KeyCode.ARROW_RIGHT) this.moveDirection = 1;
    }

    private onKeyUp(event: EventKeyboard) {
        if (event.keyCode === KeyCode.ARROW_LEFT ||
            event.keyCode === KeyCode.ARROW_RIGHT) {
            this.moveDirection = 0;
        }
    }
}
```

首次进入场景时，典型日志为：

```text
1. onLoad：缓存组件并初始化永久数据
2. onEnable：注册本次有效期的事件
3. start：其他组件已完成 onLoad，开始首次业务逻辑
随后每帧：update → lateUpdate
```

当执行 `playerNode.active = false` 时，玩家节点退出激活层级，组件调用 `onDisable`，此后不再执行 `update` 和 `lateUpdate`。再次设置 `active = true` 时，只调用 `onEnable` 并恢复逐帧更新；不会再次调用 `onLoad` 和 `start`。

如果不是停用节点，而是执行 `playerController.enabled = false`，效果类似：组件调用 `onDisable` 并停止更新，但节点上的 Sprite 等其他组件仍可继续工作。再次设置为 `true` 时调用 `onEnable`，不会重新执行 `start`。

销毁玩家节点时，如果组件此前有效，通常先进入 `onDisable`，再在销毁阶段执行 `onDestroy`。`destroy()` 不是让对象在当前语句处立即从内存中消失；不要在调用 `destroy()` 后继续修改或复用该对象。

## 四、多个组件之间的执行顺序

同一个节点挂载多个组件时，属性检查器中排在上面的组件通常先执行，可通过组件菜单的 Move Up、Move Down 调整。跨节点组件如果存在强依赖，不要依靠节点树顺序猜测执行先后。

需要明确控制生命周期优先级时，可以使用 `@executionOrder()`：

```ts
import { _decorator, Component } from 'cc';
const { ccclass, executionOrder } = _decorator;

@ccclass('GameConfig')
@executionOrder(-100)
export class GameConfig extends Component {
    onLoad() {
        console.log('优先初始化全局配置');
    }
}
```

数值越小越早执行，默认值为零。它可以影响 `onLoad`、`onEnable`、`start`、`update` 和 `lateUpdate`，但不能用来保证 `onDisable`、`onDestroy` 的顺序。

如果存在严格的业务依赖，最稳妥的方式仍然是显式编排：

```ts
onLoad() {
    this.configService.init();
    this.dataService.init();
    this.uiController.init();
}
```

这样比让三个组件分别依赖生命周期排序更直观，也更容易测试。

## 五、项目中最常见的错误

第一，反复注册事件却不注销。将 `input.on()` 写在 `onEnable`，却没有在 `onDisable` 中执行对应的 `input.off()`，节点每次重新激活都会增加一次监听，最终导致一个按键触发多次回调。最简单的规则是：`onEnable` 注册，`onDisable` 对称注销。

第二，误以为 `start` 每次激活都会执行。对象池中的敌人首次创建会调用 `start`，回收后再次激活不会再调用。如果每次复用都要恢复血量，应提供 `init(data)` 方法，或在 `onEnable` 中重置。

第三，在 `update` 中反复执行 `find()`、`getComponent()` 和资源加载。固定引用应在 `onLoad` 中缓存，资源应在进入页面前或明确的异步加载阶段处理。每帧只做必须逐帧执行的逻辑。

第四，在所有组件的 `update` 都完成前就读取最终位置。相机跟随如果写在普通 `update`，可能先于玩家移动执行，从而产生一帧滞后或抖动。将相机跟随放到 `lateUpdate`，可以读取玩家在本帧更新后的结果。

第五，让 Widget 与动画同时控制相同属性。`Widget(ALWAYS)` 会覆盖 tween 对位置和宽高的修改。可用外层节点负责适配、内层节点负责动画，避免两个系统争夺同一属性。

第六，把所有初始化都放在 `onLoad`。如果 `A.onLoad` 依赖 `B` 的完整初始化，但两个组件没有明确顺序，结果会不稳定。应改为 `onLoad` 做各自基础初始化，再由总控组件按顺序调用 `init()`，或者合理使用 `executionOrder`。

## 六、速记结论

可以用一句话记忆生命周期：

> 加载一次 `onLoad`，启用多次 `onEnable`，首次运行 `start`，逐帧先 `update` 后 `lateUpdate`，停用执行 `onDisable`，销毁结束 `onDestroy`。

可以用另一句话记忆场景搭建：

> 场景划分流程，Prefab 封装重复对象，Layer 管理显示层级，Widget 负责适配，组件只做单一职责，跨场景服务保持最少。

## 参考资料

1. [Cocos Creator 3.8—生命周期回调](https://docs.cocos.com/creator/3.8/manual/zh/scripting/life-cycle-callbacks.html)
2. [Cocos Creator 3.8—组件和组件执行顺序](https://docs.cocos.com/creator/3.8/manual/zh/scripting/component.html)
3. [Cocos Creator 3.8—场景](https://docs.cocos.com/creator/3.8/manual/zh/concepts/scene/)
4. [Cocos Creator 3.8—节点层级和渲染顺序](https://docs.cocos.com/creator/3.8/manual/zh/concepts/scene/node-tree.html)
5. [Cocos Creator 3.8—Prefab](https://docs.cocos.com/creator/3.8/manual/zh/asset/prefab.html)
6. [Cocos Creator 3.8—Canvas 组件](https://docs.cocos.com/creator/3.8/manual/zh/ui-system/components/editor/canvas.html)
7. [Cocos Creator 3.8—Widget 组件](https://docs.cocos.com/creator/3.8/manual/zh/ui-system/components/editor/widget.html)
