# Android 13 AOSP 源码添加系统预置应用实战指南

> **适用范围**：本文以 AOSP `android-13.0.0_r6`、`sdk_phone_x86_64` 模拟器为示例，讲解如何将预编译 APK 作为系统镜像中的预置应用构建、验证和排错。不同产品的分区归属、签名策略、权限白名单和 artifact path requirements 可能不同；请以目标产品的 device/product 配置为准。

![系统分区预置应用在模拟器中的示例](MyApp不可卸载.png)

## 目录

- [1. 目标与前置条件](#1-目标与前置条件)
- [2. 先区分四个概念](#2-先区分四个概念)
- [3. 选择正确的分区和模块类型](#3-选择正确的分区和模块类型)
- [4. 最小可复现方案：导入预编译 APK](#4-最小可复现方案导入预编译-apk)
- [5. 签名策略：certificate、presigned 与 default_dev_cert](#5-签名策略certificatepresigned-与-default_dev_cert)
- [6. 产品配置与 artifact path requirements](#6-产品配置与-artifact-path-requirements)
- [7. 构建、启动和验证](#7-构建启动和验证)
- [8. 常见问题排查](#8-常见问题排查)
- [9. 从本次实验得到的排错方法](#9-从本次实验得到的排错方法)
- [10. 参考资料](#10-参考资料)

---

## 1. 目标与前置条件

目标是把已有的 `MyApp.apk` 纳入 Android 13 系统镜像，使 PackageManager 在开机扫描系统分区时将其识别为系统包，并能通过：

```bash
adb shell pm path com.example.myapplication
```

查询到实际安装路径。

### 1.1 本文的示例环境

| 项目 | 示例值 |
|---|---|
| AOSP 版本 | `android-13.0.0_r6` |
| 产品 | `sdk_phone_x86_64` |
| 构建变体 | `userdebug`（示例） |
| APK 模块 | `MyApp` |
| 包名 | `com.example.myapplication`（请替换为实际包名） |
| 输入 | 一个可构建或可重新签名的预编译 APK |

### 1.2 开始前检查

1. 确认 APK 的 ABI、`minSdkVersion`、`targetSdkVersion` 与目标系统兼容。
2. 确认是单 APK 还是 split APK；`android_app_import` 的 split 场景需要额外配置，本文只覆盖单 APK 的最小示例。
3. 确认应用是否真的需要 privileged permission 或 platform 签名。绝大多数普通预置应用都不需要。
4. 用 `apksigner verify --verbose MyApp.apk` 检查输入 APK 的现有签名状态；不要只通过 `META-INF` 文件名推断签名是否有效。

---

## 2. 先区分四个概念

把 APK 放入系统镜像，不会自动获得所有“系统能力”。预置、分区、特权和签名是相互独立但会共同影响结果的维度。

| 概念 | 含义 | 不等同于 |
|---|---|---|
| 预置应用 / preloaded app | APK 被打入只读系统镜像，PackageManager 开机时扫描到 | privileged app、platform-signed app |
| system app | 位于系统分区集合中并以系统包方式被扫描的应用 | 自动获得签名权限 |
| privileged app | 位于对应分区的 `priv-app` 目录；可申请特权权限 | 自动获授所有权限、platform 签名 |
| platform-signed app | APK 使用平台证书签名 | 必须放进 `priv-app`、自动得到全部特权权限 |

![普通安装应用与系统分区预置应用的区别](Android系统中普通应用vs系统预置应用的区别.png)

### 2.1 PackageManager 如何发现预置 APK

Android 13 的 PackageManager 在启动阶段会扫描 system、system_ext、product、vendor 等系统分区中的 `app` 与 `priv-app` 目录。因此：

- `/system/app`、`/system_ext/app`、`/product/app` 都可以容纳普通预置应用；
- `/system/priv-app`、`/system_ext/priv-app`、`/product/priv-app` 用于特权应用；
- **`product_specific: true` 会改变 APK 的安装分区，但不意味着 PackageManager 不扫描 `/product/app`。**

如果 APK 已经出现在 `/product/app` 却无法通过 `pm` 找到，应该查看 PackageManager 扫描日志、最终 APK 签名、当前启动镜像和 manifest，而不是直接把原因归为 product 分区。

---

## 3. 选择正确的分区和模块类型

### 3.1 分区选择应由模块归属决定

| 目标路径 | 典型用途 | 构建属性示例 |
|---|---|---|
| `/system/app` | 通用系统组件或实验性普通预置应用 | 默认（不设置分区专属属性） |
| `/system/priv-app` | 系统核心特权应用 | `privileged: true` |
| `/system_ext/app` | 系统扩展组件 | `system_ext_specific: true` |
| `/system_ext/priv-app` | system_ext 中的特权组件 | `system_ext_specific: true` + `privileged: true` |
| `/product/app` | 产品/OEM 定制的普通应用 | `product_specific: true` |
| `/product/priv-app` | 产品/OEM 定制的特权应用 | `product_specific: true` + `privileged: true` |

`/product/app` 不是“不推荐”的分区；对产品定制应用，它往往正是合理选择。不要为了绕过构建错误，把所有应用都放进 `/system/app`。

![Android 13 中 system、system_ext、product 与 vendor 的分区定位](Android13动态分区system、product、vendor的区别.png)

### 3.2 `android_app` 与 `android_app_import`

| 模块类型 | 输入 | 适用场景 |
|---|---|---|
| `android_app` | Java/Kotlin/C++ 等源代码 | 应用随 AOSP 源码编译，例如 Settings、Launcher3 |
| `android_app_import` | 已编译的 APK | 导入预编译 APK |

如果已经拥有 `MyApp.apk`，应使用 `android_app_import`。

Settings 的配置可用于理解 **特权、签名、分区** 是三个不同属性：

```bp
android_app {
    name: "Settings",
    certificate: "platform",
    system_ext_specific: true,
    privileged: true,
}
```

这表示该模块同时选择 system_ext 分区和 priv-app 子目录；不能把 `privileged: true` 单独解释成“一定安装到 `/system/priv-app`”。

![AOSP Settings 目录结构示例](Settings目录截图.png)

![Launcher3 的 Android.bp 配置示例](Launcher3-Android.bp配置截图.png)

---

## 4. 最小可复现方案：导入预编译 APK

### 4.1 放置文件

在自己的设备/产品目录或专用目录中保存 APK 与配置。以下路径仅为演示：

```text
packages/apps/MyApp/
├── Android.bp
└── MyApp.apk
```

生产项目更推荐把模块放进自有的 device/vendor 产品目录或独立仓库，再由产品配置继承，避免修改 AOSP 的通用产品文件。

### 4.2 普通预置应用的 Android.bp

若应用是单 APK，且希望由 AOSP 开发证书重新签名：

```bp
android_app_import {
    name: "MyApp",
    apk: "MyApp.apk",
    default_dev_cert: true,
}
```

默认会安装到所选分区的 `app/MyApp/MyApp.apk`。上例未设置 `privileged`、`product_specific` 或 `system_ext_specific`，因此具体路径由产品与模块默认安装规则决定；在典型 system 产品中会落在 `/system/app/MyApp/MyApp.apk`。

### 4.3 按产品归属安装到 product

如果 `MyApp` 是产品定制的普通应用：

```bp
android_app_import {
    name: "MyApp",
    apk: "MyApp.apk",
    default_dev_cert: true,
    product_specific: true,
}
```

对应的典型安装路径是 `/product/app/MyApp/MyApp.apk`。PackageManager 会扫描该目录；若设备侧不可见，请转到 [8.4 APK 在镜像中但 pm 找不到](#84-apk-在镜像中但-pm-找不到) 排查。

### 4.4 确实需要 privileged app 时

只有应用需要特权权限，并且产品权限模型允许时，才设置：

```bp
android_app_import {
    name: "MyApp",
    apk: "MyApp.apk",
    default_dev_cert: true,
    privileged: true,
}
```

这会进入对应分区的 `priv-app`。还必须为对应分区配置合适的 `privapp-permissions-*.xml` allowlist；**仅设置 `privileged: true` 并不保证权限会被授予。**

---

## 5. 签名策略：certificate、presigned 与 default_dev_cert

Android 13 Soong 对 `android_app_import` 要求以下三者**恰好设置一个**：

- `certificate`
- `presigned`
- `default_dev_cert`

| 属性 | 适用场景 | 构建行为 |
|---|---|---|
| `default_dev_cert: true` | 开发/模拟器验证，输入 APK 可重新签名 | 使用 AOSP 默认开发证书处理最终 APK |
| `certificate: "<name>"` | 产品有明确证书策略 | 使用指定证书签名 |
| `presigned: true` | 输入 APK 已经由正确的发布证书签名，且不应改签 | 保留签名，仅做必要处理（如对齐） |

### 5.1 不要混淆输入 APK 和镜像中的最终 APK

以下两个文件可能不是同一个签名状态：

```text
输入：packages/apps/MyApp/MyApp.apk
输出：out/target/product/<product>/<partition>/app/MyApp/MyApp.apk
```

当使用 `default_dev_cert: true` 时，必须验证**构建产物**，而不是拿原始无签名 APK 做 `adb install` 后就断言镜像签名失败：

```bash
# 验证输入文件（按需）
apksigner verify --verbose packages/apps/MyApp/MyApp.apk

# 构建后验证最终产物（路径按实际产品调整）
apksigner verify --verbose \
  out/target/product/sdk_phone_x86_64/system/app/MyApp/MyApp.apk
```

> 产品发布时不要依赖 `default_dev_cert`。应使用产品正式证书，并规划签名轮换、升级兼容性和权限 allowlist。

---

## 6. 产品配置与 artifact path requirements

### 6.1 将模块加入产品

在**自有产品的 product/device makefile** 中加入模块：

```mk
PRODUCT_PACKAGES += \
    MyApp
```

为了便于说明，以下文档偶尔以 `sdk_phone_x86_64.mk` 为例；实际项目应避免直接修改 AOSP 通用文件，因为同步代码时容易产生冲突，也不利于复用。

### 6.2 artifact path requirements 是什么

artifact path requirements 是 Android 构建系统的产物路径约束：一个产品继承的组件可能声明某些路径归其管理，其他产品再向同一路径安装 APK 时会触发构建错误。

它与动态分区有关联但不是同一概念：

- **动态分区**：镜像和分区布局机制；
- **artifact path requirements**：构建期检查“哪个产品可以产出哪个路径”的规则。

并非每个 Android 13 产品添加预置 APK 都必须写 allowed list。只有构建日志明确显示路径冲突时，才根据产品继承关系决定修复方式。

### 6.3 出现路径冲突时的处理顺序

假设构建报错：

```text
... produces files inside ... artifact path requirement
Offending entries:
system/app/MyApp/MyApp.apk
```

按以下顺序处理：

1. 确认模块应属于 `system`、`system_ext` 还是 `product`；不要先加白名单。
2. 确认 `PRODUCT_PACKAGES` 是否放在正确的产品配置中。
3. 检查产品继承链和报错中指出的 requirement 产品。
4. 如果该路径归属确实合理且产品规则允许，再在**对应产品配置**中添加精确的 allowed list：

```mk
PRODUCT_ARTIFACT_PATH_REQUIREMENT_ALLOWED_LIST += \
    system/app/MyApp/MyApp.apk
```

白名单解决的是构建期路径约束，**不会决定 PackageManager 是否扫描/安装 APK**。

---

## 7. 构建、启动和验证

### 7.1 构建

```bash
source build/envsetup.sh
lunch sdk_phone_x86_64-userdebug

# 先快速验证模块能否构建
m MyApp

# 要验证镜像时，构建目标产品
m -j"$(nproc)" sdk_phone_x86_64
```

仅执行 `m MyApp` 不一定会重建完整镜像；最终需要通过完整产品构建、正确的 emulator/刷机流程启动新镜像。

### 7.2 验证最终 APK 的位置和签名

```bash
# 主机侧：确认最终产物存在。分区路径按实际配置调整。
find out/target/product/sdk_phone_x86_64 -path '*MyApp*.apk' -print

# 设备侧：确认 PackageManager 实际扫描到的 code path
adb shell pm path com.example.myapplication

# 查看包详细信息、flags、签名和 codePath
adb shell dumpsys package com.example.myapplication
```

预期示例：

```text
package:/system/app/MyApp/MyApp.apk
```

或者：

```text
package:/product/app/MyApp/MyApp.apk
```

这两种路径都可能是正确结果，取决于模块的分区属性。

### 7.3 验证应用是否可见

```bash
adb shell pm list packages | grep -i com.example.myapplication
adb shell cmd package resolve-activity --brief \
  -a android.intent.action.MAIN \
  -c android.intent.category.LAUNCHER \
  com.example.myapplication
```

“系统预置”不等于“一定显示在启动器”：要出现在应用列表，manifest 必须声明可导出的 `MAIN` + `LAUNCHER` activity，且应用不能因兼容性、用户状态或策略被禁用。

---

## 8. 常见问题排查

### 8.1 构建提示签名属性冲突

```text
One and only one of certificate, presigned, and default_dev_cert must be set
```

**原因**：三个签名属性没有恰好设置一个。

**处理**：

- 开发验证：`default_dev_cert: true`；
- 已有正确发布签名且不应改签：`presigned: true`；
- 产品证书：`certificate: "<certificate-name>"`。

### 8.2 `INSTALL_PARSE_FAILED_NO_CERTIFICATES`

```text
Failure [INSTALL_PARSE_FAILED_NO_CERTIFICATES: Failed to collect certificates]
```

**可能原因**：输入 APK 无签名或签名无效。

**正确判断方法**：

```bash
# 分别验证输入 APK 与系统镜像的最终 APK
apksigner verify --verbose packages/apps/MyApp/MyApp.apk
apksigner verify --verbose out/target/product/<product>/<path>/MyApp.apk
```

不要把对原始 APK 的 `adb install` 失败，直接当作最终系统镜像 APK 的失败证据。

### 8.3 artifact path requirements 错误

**现象**：构建提示某个 APK 产出在其他产品声明的 artifact path requirement 内。

**处理**：先检查模块分区归属和产品继承关系；只有必要时在相应产品配置中添加精确 allowed list。不要把该 allowed list 写成所有预置 APK 的固定步骤。

### 8.4 APK 在镜像中但 `pm` 找不到

**现象**：

```bash
adb shell ls /product/app/MyApp/
adb shell pm path com.example.myapplication
```

前者能找到文件，后者没有输出。

**排查顺序**：

```bash
# 1. 确认正在运行的确实是刚构建的镜像
adb shell getprop ro.build.fingerprint
adb shell getprop ro.product.name

# 2. 查看 PackageManager 对系统目录扫描和解析的日志
adb logcat -b system -d -s PackageManager PackageManagerService PackageInstaller installd

# 3. 从设备取回实际 APK，验证最终签名
adb pull /product/app/MyApp/MyApp.apk /tmp/MyApp.final.apk
apksigner verify --verbose /tmp/MyApp.final.apk

# 4. 检查包名是否与查询值一致
adb shell pm list packages | grep -i myapp

# 5. 检查应用是否被禁用或被已有 data 分区状态影响
adb shell dumpsys package com.example.myapplication
```

**重要结论**：`product_specific: true` 只选择 product 分区；Android 13 PackageManager 会扫描 `/product/app` 和 `/product/priv-app`。请依据日志定位解析、签名、镜像或用户状态问题。

### 8.5 系统包存在但启动器没有显示

检查：

- manifest 是否有 `MAIN` / `LAUNCHER` intent filter；
- activity 是否 `exported="true"`；
- 当前用户是否启用该包；
- 是否因为设备策略、兼容性或 package state 被隐藏；
- 用 `cmd package resolve-activity` 是否能解析到启动 activity。

### 8.6 privileged permission 没有授予

检查：

1. APK 是否真的位于目标分区的 `priv-app`；
2. `privapp-permissions-*.xml` 是否在**同一分区**且 package name/permission name 正确；
3. `logcat` 是否有 privileged permission allowlist 拒绝信息；
4. 平台签名、签名权限和 privileged permission 是否被混淆。

---

## 9. 从本次实验得到的排错方法

把探索过程与最终方案分开，能避免把偶然现象总结为通用规则。

### 9.1 先确认“构建产物”，再确认“设备实际扫描结果”

一个完整证据链至少应包含：

1. `m MyApp` 或产品构建成功；
2. `out/target/product/<product>/.../MyApp.apk` 的最终产物存在；
3. 最终产物通过签名验证；
4. 新镜像确实已启动；
5. `pm path` / `dumpsys package` 能定位 PackageManager 扫描结果；
6. 失败时保留 PackageManager 日志，而不是仅根据文件是否存在推断原因。

### 9.2 从已有 AOSP 模块学习，但要保留边界

观察 Settings、Launcher3 等模块是有效方法，但不能原样复制其 `platform` 签名、`privileged` 或 `system_ext_specific` 属性。每个属性应回答一个具体问题：

- 模块属于哪个分区？
- 是否需要 `priv-app`？
- 最终 APK 应由哪把证书签名？
- 是否真的需要特权权限，以及 allowlist 是否完整？
- 产品构建规则是否允许该路径？

![packages/apps 中现有模块的目录结构示例](packages下apps目录结构截图.png)

### 9.3 发布前检查清单

- [ ] 记录 AOSP tag/commit、目标产品与 build variant。
- [ ] `certificate`、`presigned`、`default_dev_cert` 恰好设置一个。
- [ ] 分区选择符合模块归属，而非为了规避构建报错。
- [ ] 若 `privileged: true`，对应分区的 allowlist 已配置并验证。
- [ ] 已验证最终构建 APK，而非只验证输入 APK。
- [ ] 已用 `pm path`、`dumpsys package` 和 PackageManager 日志验证设备结果。
- [ ] 已区分“预置成功”“可启动”“拥有特权权限”这三个独立目标。

---

## 10. 参考资料

1. AOSP Android 13 r6：`build/soong/java/app_import.go`（`android_app_import`、签名与安装路径）
2. AOSP Android 13 r6：`frameworks/base/services/core/java/com/android/server/pm/InitAppsHelper.java`（系统分区目录扫描）
3. AOSP Android 13 r6：`build/make/core/artifact_path_requirements.mk`（产物路径约束）
4. [AOSP 动态分区文档](https://source.android.com/docs/core/ota/dynamic_partitions)
5. [AOSP privileged permission allowlist 文档](https://source.android.com/docs/core/permissions/perms-allowlist)
6. [Android APK 签名文档](https://source.android.com/docs/security/features/apksigning)

---

*本文基于 Android 13.0.0_r6 AOSP 源码整理。示例中的路径、包名、产品和证书名称均需按实际项目调整。*
