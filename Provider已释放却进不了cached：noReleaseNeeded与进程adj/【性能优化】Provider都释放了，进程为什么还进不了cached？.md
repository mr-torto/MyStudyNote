# 【性能优化】Provider 都释放了，进程为什么还进不了 cached？

一次跨进程 Provider 的后台回收问题中，服务端已经退到后台，客户端也在退后台时注销了监听、释放了 `ContentProviderClient`，服务端进程的 adj 却始终进不了预期的 900+ 区间。继续检查引用计数，发现提供 Provider 的进程使用 system UID，命中了 `noReleaseNeeded=true` 的特殊处理。这个案例的关键，在于业务对象的释放与系统维护的进程依赖之间，还有一层框架引用计数。

本文以 **AOSP Android 11 / API 30，`android-11.0.0_r1`** 为源码基线，解释这条路径及其对 OOM adj 的影响。具体设备上的最终归因，还需要把 Provider 连接与 adj 原因对应起来。

## 一、退后台之后，到底还有什么没有释放

### 1.1 问题背景：客户端的使用与释放代码

下面是这个问题对应的简化客户端实现。`PROVIDER_URI` 是远端 Provider 的真实 URI；`ContentObserver` 只用于接收数据变化通知，`ContentProviderClient` 则用于发起需要显式持有客户端的调用。两者是独立资源，因此在退出页面或停止功能时分别清理。

```kotlin
private val PROVIDER_URI = Uri.parse("content://com.example.remote.provider/items")

private var providerClient: ContentProviderClient? = null

private val providerObserver = object : ContentObserver(Handler(Looper.getMainLooper())) {
    override fun onChange(selfChange: Boolean, uri: Uri?) {
        // 仅处理仍然需要的内容变更。
    }
}

fun startRemoteProviderWork() {
    // acquireContentProviderClient() 返回 null 说明当前找不到该 Provider。
    val client = requireNotNull(
        contentResolver.acquireContentProviderClient(PROVIDER_URI)
    ) { "Remote provider is unavailable" }
    providerClient = client

    contentResolver.registerContentObserver(
        PROVIDER_URI,
        true,       // 同时监听子路径的变化。
        providerObserver
    )

    // 此处按 Provider 自己的契约使用 client，例如 query/call/openFile。
    client.query(PROVIDER_URI, null, null, null, null)?.use { cursor ->
        // 读取结果；Cursor 也必须及时关闭。
    }
}

fun stopRemoteProviderWork() {
    // 观察者由 ContentResolver 管理，和 ContentProviderClient 不是同一笔引用。
    contentResolver.unregisterContentObserver(providerObserver)

    // close() 只对同一个 ContentProviderClient 生效一次。
    providerClient?.close()
    providerClient = null
}
```

这段代码刻意把获取与释放写在同一组方法里，避免把 `ContentProviderClient`、Cursor 或观察者遗留在页面外。实际项目中还需要避免重复调用 `startRemoteProviderWork()`；若页面可能多次启动，应先停止旧会话，或用状态机确保只持有一组资源。

复现时，客户端已经在进入后台前调用 `stopRemoteProviderWork()`：观察者已注销、`ContentProviderClient` 已 `close()`、查询返回的 `Cursor` 也已关闭。按常规理解，Provider 依赖应该随之解除；但服务端 adj 仍不能进入 900+。问题由此转向：**这次 `close()` 最终有没有让 AMS 移除对应的 `ContentProviderConnection`？**

先明确本文讨论的两个进程：

- **客户端进程：** 通过 `ContentResolver` 获取远端 Provider，持有 `ContentProviderClient`，执行查询或其他调用。
- **服务端进程：** 实际承载 Provider，系统会根据它自身的组件状态和其他进程对它的依赖计算重要性。

这里的 adj 指进程的 OOM adjustment。数值越小，通常越不容易被内存回收；Android 11 的 cached adj 范围是 900～999。进入 cached 表示进程已处于可缓存、可回收的等级，并不代表会立即被杀。

“两个页面都退后台了”还不足以推导“两个进程都应该进入 cached”。后台进程仍可能有 Service、其他客户端依赖或系统角色。这个案例还多了一项特殊条件：**即使客户端已经完成业务清理，`noReleaseNeeded` 也可能让框架的 Provider 连接继续保留；当连接仍在影响服务端重要性时，服务端就可能无法进入预期的 cached 等级。**

为了找到是哪一步没有发生，需要区分三件事：

| 清理动作 | 直接影响的对象 | 能否证明 AMS 中的 Provider 连接已消失 |
|---|---|---|
| 注销业务监听或 `ContentObserver` | 业务回调关系或内容观察者注册 | 不能；要看具体接口及其持有的资源 |
| `ContentProviderClient.close()` | 这个客户端包装对象，以及它对应的一次 Provider release | 不能；还要经过客户端引用计数 |
| 最后一个框架引用释放，AMS 移除连接 | `ContentProviderConnection` 及进程间依赖 | 才能确认这条连接已被拆除 |

因此，排查不能停在“已经执行 close”的日志上，还要继续追到系统侧连接是否存在。

## 二、system UID Provider 为什么会得到特殊处理

### 2.1 服务端设置 `noReleaseNeeded`

AMS，即 ActivityManagerService，为 Provider 建立 `ContentProviderRecord` 时，会根据提供方的 UID 和包名设置 `noReleaseNeeded`。重点看下面的构造函数节选：

```java
// ContentProviderRecord 构造函数节选。
uid = ai.uid;
noReleaseNeeded = (uid == 0 || uid == Process.SYSTEM_UID)
        && (_name == null
            || !"com.android.settings".equals(_name.getPackageName()));
```

这段判断覆盖 root UID 和 `Process.SYSTEM_UID`，同时排除了 `com.android.settings`。它检查的是提供方的 `ApplicationInfo.uid`，不是“是否预装”“是否平台签名”，也不是客户端的 UID。[源码：ContentProviderRecord.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/services/core/java/com/android/server/am/ContentProviderRecord.java)

system UID 应用进程也不等同于 `system_server`。前者可能是独立应用进程，仍然有自己的组件、连接和 OOM adj 计算过程。

随后，`ContentProviderRecord.newHolder()` 将这个值带进 `ContentProviderHolder`，客户端获取远端 Provider 时会收到它。`noReleaseNeeded` 因而会直接影响客户端安装 Provider 后的引用管理。

### 2.2 客户端把本地计数初始化为 1000 / 1000

`ActivityThread.installProvider()` 在首次为这个远端 Binder 建立本地引用记录时，会根据该标志选择不同的初始化方式。下面是相关分支节选：

```java
if (noReleaseNeeded) {
    prc = new ProviderRefCount(holder, client, 1000, 1000);
} else {
    prc = stable
            ? new ProviderRefCount(holder, client, 1, 0)
            : new ProviderRefCount(holder, client, 0, 1);
}
mProviderRefCountMap.put(jBinder, prc);
```

普通 Provider 从一次 stable 或 unstable 引用开始计数；`noReleaseNeeded` 分支则将两类计数都初始化为 1000。这是框架用于保留 Provider 的特殊计数策略，并不表示实际存在 1000 个客户端。[源码：ActivityThread.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/core/java/android/app/ActivityThread.java)

还要区分这两层记录：

- **客户端 `ProviderRefCount`：** 管理当前客户端进程内对同一个 Provider Binder 的使用。
- **AMS `ContentProviderConnection`：** 管理客户端进程与提供方之间的连接，也有自己的 stable / unstable 计数。

两层计数不要求数值相同。AMS dump 中没有出现 1000，并不能说明客户端没有命中这个分支。

## 三、为什么 `close()` 执行了，连接还在

### 3.1 `ContentProviderClient` 只释放自己对应的一次使用

`ContentProviderClient.close()` 会进入 `closeInternal()`。下面的节选保留了它只执行一次，以及选择 stable / unstable 释放路径的逻辑：

```java
// closeInternal() 节选，省略 CloseGuard 和 ANR 检测清理。
if (mClosed.compareAndSet(false, true)) {
    if (mStable) {
        return mContentResolver.releaseProvider(mContentProvider);
    } else {
        return mContentResolver.releaseUnstableProvider(mContentProvider);
    }
} else {
    return false;
}
```

因此，对同一个对象反复调用 `close()` 不会不断扣减底层引用计数，也不应该通过循环 release 的方式去“消耗”那两个 1000。[源码：ContentProviderClient.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/core/java/android/content/ContentProviderClient.java)

### 3.2 双零条件决定是否进入最后一次移除

沿 `ContentResolver` 的释放路径继续向下，会进入 `ActivityThread.releaseProvider()`。以 stable 引用为例，它先减少 `stableCount`，降到零时才进一步判断 unstable 引用是否也已清空。

普通 Provider 在最后一次 release 后，还会经历延迟移除：客户端安排 `REMOVE_PROVIDER` 消息，再由 `completeRemoveProvider()` 调用 AMS 的 `removeContentProvider()`。API 30 的客户端保留时间常量为 1000 ms，期间如果再次获取 Provider，还可能取消这次移除。

下面用一张流程图表示两个分支的差别，省略 Binder 传输和异常处理：

```mermaid
flowchart TD
    A[ContentProviderClient.close] --> B[ContentResolver 释放 Provider]
    B --> C[ActivityThread.releaseProvider 更新本地引用计数]
    C --> D{stable 与 unstable 是否都已归零}
    D -->|否| E[保留本地记录与现有框架连接]
    D -->|是| F[安排延迟 REMOVE_PROVIDER]
    F --> G[completeRemoveProvider]
    G --> H[AMS.removeContentProvider]
    H --> I[AMS 连接计数归零后移除 ContentProviderConnection]
```

对于从 `1000 / 1000` 起步的特殊分支，正常的成对获取与释放不会达到预期的双零状态。以首次获取 stable client 为例，它关闭后可以从 `1000 / 1000` 变为 `999 / 1000`；这是源码逻辑示意，不是设备上的实测 dump。

这也解释了为什么继续注销业务监听、释放 Java 对象甚至等待 GC，都不一定改变结果：决定移除的条件在框架引用管理中。

## 四、连接保留之后，怎样影响服务端 adj

### 4.1 OomAdjuster 沿客户端依赖计算重要性

AMS 创建 Provider 连接时，会把同一个 `ContentProviderConnection` 放入提供方的 `cpr.connections` 和客户端的 `conProviders`。连接计数归零时，`decProviderCountLocked()` 才会从这些集合中移除它。[源码：ActivityManagerService.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/services/core/java/com/android/server/am/ActivityManagerService.java)

计算服务端优先级时，`OomAdjuster` 会遍历服务端发布的 Provider，再遍历各个 Provider 的连接，取出对应客户端。

相关代码的结构如下，为突出依赖关系省略了循环条件和中间判断：

```java
// computeOomAdjLocked() 相关逻辑节选。
ContentProviderConnection conn = cpr.connections.get(i);
ProcessRecord client = conn.client;

// 中间会计算或读取客户端的重要性，并处理循环依赖。
int clientAdj = client.getCurRawAdj();
int clientProcState = client.getCurRawProcState();
```

在满足具体分支条件时，客户端的重要性会传递到提供方。框架还会记录 `adjType`、`adjSource` 和 `adjTarget`，分别帮助定位原因类型、依赖来源以及目标 Provider。[源码：OomAdjuster.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/services/core/java/com/android/server/am/OomAdjuster.java)

所以这个案例需要连起来的证据是：连接仍然存在；连接指向的客户端仍然具有较高重要性；服务端的 adj 计算确实受到了这条连接影响。

### 4.2 `noReleaseNeeded` 不会直接冻结 adj

在这条 Provider 路径上，`noReleaseNeeded` 影响引用释放，`OomAdjuster` 则根据当前进程状态和依赖重新计算 adj。二者之间通过保留下来的连接发生作用。

这带来几个重要边界：

- **客户端进入后台，仍可能不是 cached。** 它可能继续承载 Service，或者被其他进程依赖。需要检查客户端实际 adj 和进程状态。
- **连接存在，不保证服务端一直保持某个固定 adj。** 客户端状态变化后，依赖传递的结果也可能变化；`hasShownUi` 等条件还会影响具体分支。
- **如果所有相关客户端都已 cached，仍然到不了 cached，就要查其他原因。** 包括 `persistent`、`maxAdj`、Service 绑定、外部 Provider handle 和厂商策略。
- **Provider 连接已经移除后，也可能短暂受到最近使用记录影响。** Android 11 还有 `lastProviderTime` 与服务端 `CONTENT_PROVIDER_RETAIN_TIME` 对应的 `recent-provider` 路径，它与客户端的延迟移除是两项不同机制。

因此，结论不能扩大为“所有 system UID 进程都不会调整 adj”。当前需要解释的是一条 Provider 依赖为何没有按业务预期被拆除，以及它是否仍然限制着该进程的重要性。

## 五、遇到同类问题，按什么顺序取证

最有效的排查顺序是：先确认身份，再看连接，最后看 adj 原因。下面的检查步骤可以用于复现时建立证据，命令中的名称需要替换成目标进程或 Provider。

### 5.1 先在三个时点保存完整状态

在调用前、调用后、客户端关闭对象并退后台后，各保存一组进程和 Provider dump：

```sh
adb shell dumpsys activity providers > providers.txt
adb shell dumpsys activity processes > processes.txt
```

不同阶段应使用不同文件名保存，避免覆盖。重点对比提供方 UID、目标 Provider 记录、连接的客户端、stable / unstable 计数，以及两端进程的 adj 和进程状态。输出字段与缩写会随系统分支变化，应结合该分支的 dump 实现理解。

具备读取权限时，可以再检查内核实际使用的值：

```sh
# 将 SERVER_PID 替换为当前服务端 PID。
adb shell cat /proc/SERVER_PID/oom_score_adj
```

这个值用于确认结果，不会解释结果为什么产生；原因仍要回到 AMS 的进程记录和依赖关系中查。

### 5.2 `dumpsys activity providers`：从 Provider 记录查看服务端连接

`dumpsys activity providers` 展示的是 `system_server` 中 AMS 维护的全局 Provider 记录。排查时先按 authority 找到目标 `ContentProviderRecord`，再只阅读这条记录所属的完整区块；不要只搜索全局的 `Connections:`，否则很容易把相邻 Provider 的连接误判到目标上。

```sh
PROVIDER_AUTHORITY='com.example.remote.provider'
adb shell dumpsys activity providers > providers.txt
rg -n -C 16 "$PROVIDER_AUTHORITY" providers.txt
```

目标区块重点看以下内容：

| 输出项 | 表示什么 | 排查含义 |
|---|---|---|
| `ContentProviderRecord{...}`、authority、组件名 | AMS 中的目标 Provider | 确认找对了 authority 和 user；多用户场景必须注意 `u0` 等 user 标识 |
| `process=ProcessRecord{...}` | 当前承载该 Provider 的服务端进程 | 用于与服务端进程名、pid 交叉核对 |
| `Connections:` 下的 `-> ...` | AMS 记录的普通客户端 Provider 连接 | `close()` 后客户端仍在这里，说明框架连接尚未释放，继续查业务持有、重复 acquire 或延迟回收 |
| `externals:` | 来自外部句柄的 Provider 引用计数 | 它不同于普通 app-client 连接；即使 `Connections:` 为空，也要检查这里是否仍有外部引用 |

这个命令最适合回答“AMS 是否还认为有人连着这个 Provider”。它不能展示客户端进程中 `ActivityThread` 的 `ProviderRefCount` 细节，也不能仅凭 `Connections:` 为空就证明服务端一定会进入 cached：还需要结合进程的 OOM 状态和其他组件依赖判断。

### 5.3 `dumpsys activity processes`：从客户端和服务端进程交叉核对

`dumpsys activity processes` 按 `ProcessRecord` 输出 AMS 眼中的进程状态。它用于把同一条 Provider 关系分别从客户端和服务端核对：客户端看自己连接了谁，服务端看自己发布了什么。

```sh
CLIENT_PROCESS='com.example.client'
SERVER_PROCESS='com.example.server'
adb shell dumpsys activity processes > processes.txt
rg -n -C 24 "$CLIENT_PROCESS|$SERVER_PROCESS" processes.txt
```

进入对应的 `ProcessRecord` 区块后，关注：

| 所在进程 | 输出项 | 正确解读 |
|---|---|---|
| 客户端 | `Connected Providers:` | 这是该客户端在 AMS 中保存的 Provider 连接。关闭 `ContentProviderClient` 后，目标 Provider 不应继续出现在这里。 |
| 服务端 | `Published Providers:` | 这是该进程发布过的 Provider 列表，只能证明它是提供方；条目仍在并不代表仍有客户端连接。 |
| 两端 | `curAdj`、`setAdj`、`curProcState` 等进程状态字段（设备输出可能略有差异） | 用于确认当前/最近一次 OOM 计算结果；应再配合 `dumpsys activity oom` 查具体 adj 来源。 |

应把客户端的 `Connected Providers:`、服务端的 `Published Providers:` 与 `providers.txt` 中同一 authority 的 `Connections:` 一起看。客户端条目和服务端连接记录都消失，才可较有把握地判断 AMS 已解绑普通 Provider 连接。`dumpsys activity processes` 同样看不到应用进程内的 `ProviderRefCount` 初始计数，因此它不能单独否定 `noReleaseNeeded` 路径的影响。

### 5.4 怎样确认客户端与服务端是否已经解绑

确认解绑时，不要只在客户端日志中搜索 `close()`，也不要只看服务端的 adj。**同一条 `ContentProviderConnection` 被 AMS 同时保存在两端：服务端的 Provider 记录中是 `Connections:`，客户端进程记录中是 `Connected Providers:`。** 两边在 close 后都不再出现，才能把这条框架连接判定为已解绑。

先定义三个可替换变量；`PROVIDER_AUTHORITY` 使用 manifest 中声明的 authority，`CLIENT_PROCESS` 和 `SERVER_PROCESS` 使用实际进程名。建议在调用前、调用后、`stopRemoteProviderWork()` 返回后和等待至少 1 秒后分别执行一次，保存为不同文件。

```sh
# 在主机终端执行；替换为真实值。
PROVIDER_AUTHORITY='com.example.remote.provider'
CLIENT_PROCESS='com.example.client'
SERVER_PROCESS='com.example.server'
TAG='after-close'

adb shell dumpsys activity providers > "providers-${TAG}.txt"
adb shell dumpsys activity processes > "processes-${TAG}.txt"
adb shell dumpsys activity oom > "oom-${TAG}.txt"

# 主机侧筛出 Provider 记录、两端进程记录与 OOM 原因附近的行。
rg -n -C 12 "${PROVIDER_AUTHORITY}|${CLIENT_PROCESS}|${SERVER_PROCESS}|Connected Providers:|Published Providers:|Connections:" \
  "providers-${TAG}.txt" "processes-${TAG}.txt" "oom-${TAG}.txt"
```

若本机没有 `rg`，可将最后一条换成：

```sh
# macOS / Linux 主机侧的兜底筛选方式。
grep -n -E -C 12 "com\.example\.remote\.provider|com\.example\.client|com\.example\.server|Connected Providers:|Published Providers:|Connections:" \
  "providers-${TAG}.txt" "processes-${TAG}.txt" "oom-${TAG}.txt"
```

检查输出时，按下面两端做交叉确认。

| 位置 | 预期看到的内容 | 如何判定 |
|---|---|---|
| `dumpsys activity providers` 中目标 authority 的记录 | `Connections:` 下的 `->` 行，通常包含客户端进程、`s` / `u` 引用计数等连接信息 | close 后仍有指向 `CLIENT_PROCESS` 的行，说明 AMS 仍保留服务端到该客户端的 Provider 连接 |
| `dumpsys activity processes` 中客户端进程记录 | `Connected Providers:` 下的目标 Provider | close 后目标 Provider 仍在，说明客户端进程侧仍持有该连接 |
| `dumpsys activity processes` 中服务端进程记录 | `Published Providers:` 下的目标 Provider | 用于确认当前查看的是承载目标 Provider 的进程；它本身存在不等于仍被客户端引用 |
| `dumpsys activity oom` 或服务端的进程记录 | `adjType`、`adjSource`、`adjTarget`，以及 `setAdj` / `curAdj` | `adjType=provider`，且 source 指向该客户端、target 指向目标 Provider，才支持“这条连接正在抬高服务端 adj” |

可以把判断压缩成一个四步检查：

1. **服务端 Provider 的 `Connections:` 仍有客户端：** 未解绑。
2. **客户端的 `Connected Providers:` 仍有目标 Provider：** 未解绑。
3. **两端都没有对应条目：** 这条 AMS Provider 连接已解绑；此时服务端不进 cached 要查其他保活原因。
4. **连接仍在且服务端 `adjType=provider`：** 连接不仅存在，而且正在参与 adj 计算；继续确认 `adjSource` 是否就是这个客户端。

不同厂商 Android 的 dump 排版和缩写可能有差异，因此不要依赖某一行的固定文本。关键是把 authority、客户端进程、服务端进程和同一时点的 adj 原因对应起来。若设备对普通 shell 用户隐藏完整的 AMS 进程信息，应在 userdebug / eng 环境或具备相应调试权限的环境执行；信息缺失不能当作“已经解绑”的证据。

### 5.5 把三个证据对应到同一个 Provider

| 证据 | 具体检查内容 | 能支持的判断 |
|---|---|---|
| 命中策略 | 提供方 UID、包名、`noReleaseNeeded`；必要时增加定点日志 | 确认是否进入特殊引用管理分支 |
| 连接保留 | close 前后同一 Provider 的 `connections`，以及对应客户端 | 确认业务关闭之后框架依赖是否仍在 |
| adj 原因 | 服务端的 adj 类型、来源客户端和目标组件；客户端当前重要性 | 确认这条依赖是否影响了最终 adj |

`adjType=provider` 是重要线索，但不能只看一个标签。需要继续对上具体客户端和 Provider；如果最终原因是其他 Service 或固定 `maxAdj`，就应该沿那个来源继续追。

源码里还存在 `cch-ui-provider`、`recent-provider`、`ext-provider` 等不同原因，分别涉及不同的条件，不应归为同一个“引用没有释放”问题。

### 5.6 用可控实验区分策略与业务泄漏

在测试环境中，可以比较普通 UID Provider 与命中 `noReleaseNeeded` 的 Provider，在相同客户端调用、释放流程下的连接变化。两组都应核实稳定和非稳定引用、未关闭的 Cursor 或文件资源，以及并发调用，避免同时引入其他差异。

另一个观察点是客户端进程退出前后：进程清理路径会处理它持有的 Provider 连接。如果客户端存活时业务 close 无法拆除连接，而退出后连接消失，并且服务端 adj 原因随之改变，就能进一步缩小范围。不过进程退出还会清理其他依赖，实验中仍要把变化对应到目标连接。

这些实验用于验证机制，不应把强制结束客户端作为产品修复方案，也不能在没有实际数据时预设 adj 一定回到某个值。

## 六、修复应该落在哪一层

业务侧仍然要按接口约定注销监听、关闭 `ContentProviderClient`、Cursor 和文件资源。这些清理保证业务生命周期正确，但无法覆盖框架为特定 Provider 设置的保留策略。

如果提供方使用 system UID，只是历史配置，而这个组件实际需要按普通后台进程回收，可以评估把 Provider 所在功能放到独立、非 system UID 的应用进程体系中。**仅在同一个 system UID 应用内改一个 `android:process` 名称，不会改变这个 UID 条件。** 真正拆分 UID 涉及权限、数据归属、签名与升级兼容，需要作为架构变更处理。

对能够修改系统的项目，应先核实目标 Android 分支和厂商改动，再评估是否需要为特定组件调整引用策略。直接全局关闭 `noReleaseNeeded` 会改变系统 Provider 的既有行为，需要验证并发 acquire / release、连接清理、Provider 重启及客户端恢复，不能只验证一次退后台后 adj 是否下降。

如果连接已经正常消失，继续修改释放逻辑就没有意义。此时应依据实际 adj 原因，处理服务绑定、固定优先级或其他依赖。

这个案例最终要回答的，是“业务停止使用之后，系统还保留着哪条依赖”。把 `noReleaseNeeded`、客户端引用计数、AMS 连接和最终 adj 原因对应起来，才能确定修复位置。

## 参考源码

以下链接均固定到 AOSP `android-11.0.0_r1`，其他版本需要重新核对实现。

- [ContentProviderRecord.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/services/core/java/com/android/server/am/ContentProviderRecord.java)：`noReleaseNeeded` 的设置与 `newHolder()` 传递。
- [ActivityThread.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/core/java/android/app/ActivityThread.java)：`installProvider()`、`incProviderRefLocked()`、`releaseProvider()`、`completeRemoveProvider()`。
- [ContentProviderClient.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/core/java/android/content/ContentProviderClient.java)：`close()` 与 `closeInternal()`。
- [ActivityManagerService.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/services/core/java/com/android/server/am/ActivityManagerService.java)：`incProviderCountLocked()`、`decProviderCountLocked()` 及进程退出清理。
- [OomAdjuster.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/services/core/java/com/android/server/am/OomAdjuster.java)：Provider 依赖、最近使用记录与 `maxAdj` 对重要性的影响。
- [ProcessList.java](https://android.googlesource.com/platform/frameworks/base/+/android-11.0.0_r1/services/core/java/com/android/server/am/ProcessList.java)：cached adj 范围等进程优先级常量。
