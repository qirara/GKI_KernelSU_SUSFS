<div align="center">

# 🧩 进阶功能文档

**GhostLock 安全修复 · Droidspaces 容器支持 · 自定义提交配置 · 伪装 `/proc/config.gz`**

[English](advanced-features-en.md) | 简体中文

[⬅ 返回 README](../README.md)

---

</div>

## 目录

- [🛡️ GhostLock 安全修复](#️-ghostlock-安全修复)
- [🧪 Droidspaces 容器支持（实验性）](#-droidspaces-容器支持实验性)
- [🔧 自定义提交配置](#-自定义提交配置)
- [🧪 伪装 `/proc/config.gz`（Stock Config）](#-伪装-procconfiggzstock-config)

---

## 🛡️ GhostLock 安全修复

GhostLock 是影响 Linux 内核的一组高风险漏洞，包括 `CVE-2026-43499` 和 `CVE-2026-53163`。攻击者不需要 Root 权限，也不需要额外的内核模块，只要能够在设备上运行普通应用或本地代码，就可能利用该漏洞。

### 可能造成的危害

- **系统崩溃或强制重启：** 普通应用即可触发内核崩溃，导致设备无法正常使用，未保存的数据也可能丢失。
- **本地权限提升：** 更复杂的利用可以绕过 Android 权限边界，让普通应用获得内核级权限，进而控制整个设备。
- **现成利用已经公开：** 目前已有拒绝服务 PoC，以及针对 Android ARM64 平台的完整提权利用链，风险不再停留在理论阶段。
- **没有可靠的临时规避方法：** 常见的权限限制、应用隔离或系统加固只能增加利用难度，无法彻底阻止系统崩溃或其他利用方式。

该漏洞不能直接从网络远程触发，但恶意应用、共享运行环境中的不可信程序，或者已经通过其他漏洞取得代码执行能力的攻击者，都可以进一步利用它。因此，安装来源不明的应用、模块或脚本时尤其需要注意。

本项目支持在构建 5.10、5.15、6.1、6.6 和 6.12 内核时检查并应用完整修复。该选项默认关闭，如需加入 GhostLock 防护，请在触发构建时手动开启 `CVE-2026-43499 rtmutex 修复链`。两个漏洞的修复必须同时存在，工作流会自动处理这一点；已经包含完整修复的内核不会重复打补丁。

该修复已完成 [84 个内核版本的全量构建验证](https://github.com/zzh20188/GKI_KernelSU_SUSFS/actions/runs/29509099128)。如果想了解漏洞原理、受影响范围、公开利用和缓解措施，请阅读 CIQ 的详细文章：[GhostLock Mitigation](https://kb.ciq.com/article/rocky-linux/rl-ghostlock-mitigation)。

---

## 🧪 Droidspaces 容器支持（实验性）

> **实验性功能：** 不保证所有 GKI 版本均能成功构建或启动，刷入前请务必备份 Boot 镜像。
>
> **TIPS：** 工作流使用的是 [Droidspaces](https://github.com/ravindu644/Droidspaces-OSS) 的 [官方补丁](https://github.com/ravindu644/Droidspaces-OSS/tree/main/Documentation/resources/kernel-patches/GKI) ，如有更好的补丁可以提个issues，此外由于存在三个补丁，或许需要反复试验以确保其中一个适配你的机型，请根据他人或实际经验来选择。

[Droidspaces](https://github.com/ravindu644/Droidspaces-OSS) 是一个轻量级的 Linux 容器工具，可以在 Android 上运行完整的 Linux 环境（支持 systemd、OpenRC 等），用于搭建开发环境、运行服务器等场景。

**支持范围：** 5.10 / 5.15 / 6.1 / 6.6 / 6.12

**使用方式：** 在手动触发构建时，选择 `Droidspaces 容器支持` 选项：

| 选项 | 说明 |
|:---:|:---|
| `off` | 关闭（默认） |
| `678` | 使用 6_7_8 槽位补丁（推荐） |
| `123` | 使用 1_2_3 槽位补丁（备用） |
| `345` | 使用 3_4_5 槽位补丁（备用） |

> **提示：** 6.12 内核仅有一个补丁，选择任意非关闭选项即可。

**如果构建失败或刷入后 bootloop：** 可尝试切换到其他槽位补丁（如 678 → 123 或 345），不同内核子版本可能适用不同的补丁。

---

## 🔧 自定义提交配置

通过 [`config/config`](../config/config) 文件可以指定 SUSFS 和 SukiSU 使用特定的 commit。

**什么是提交 (commit)？**

提交是一串哈希字符串，代表仓库在某个时间点的状态。例如将 sukisu 设为 `4b8644515fe6d87a109129e590ccd9d33a855dca`，即使用 1 月 30 日的 SukiSU 版本编译内核。

**为什么要指定提交？**

- 当上游仓库更新引入 bug 或兼容性问题时，可回退到稳定版本
- 当 SUSFS 与 SukiSU 版本不同步导致编译失败时，可手动指定兼容的版本

**如何获取提交哈希？**

- SUSFS: [susfs4ksu](https://gitlab.com/simonpunk/susfs4ksu)
- SukiSU: [SukiSU-Ultra commits/builtin](https://github.com/SukiSU-Ultra/SukiSU-Ultra/commits/builtin/)

以 SUSFS 为例，先选择分支，再复制对应提交的哈希值：

![选择分支](../assets/susfs_branch.png)
![复制提交](../assets/susfs_commit.png)

```ini
# 启用自定义提交
custom=true

# SUSFS 各分支的 commit hash
gki-android12-5.10=
gki-android13-5.15=
gki-android14-6.1=
gki-android15-6.6=

# SukiSU 的 commit hash
sukisu=
```

> 留空则使用该分支的最新提交。

### AnyKernel3 固定提交与构建来源清单

AnyKernel3 刷机包里带有 busybox、magiskboot、magiskpolicy 等预编译二进制，刷入时会以 root 身份在手机上运行，因此工作流把它固定在一个已核对过的提交上（见 `build.yml` 中的 `ANYKERNEL_COMMIT`）。需要升级时，可以修改该默认值，或者在仓库 **Settings → Secrets and variables → Actions → Variables** 中新建变量 `ANYKERNEL3_COMMIT` 填入新的提交哈希。

每次构建都会生成 `build-info.txt`，记录 GKI 源码、KernelSU、SUSFS、AnyKernel3 及各补丁仓库实际使用的提交，以及产物的 sha256（`上传全部` 模式另附 `SHA256SUMS.txt`）。刷机前可以用它核对下载的文件是否完整、来源是否符合预期。

### fastboot 直刷 boot.img 的分区大小

`上传全部` 模式产出的 `boot.img` / `boot-gz.img` / `boot-lz4.img` 带有 AVB 尾部。bootloader 从 boot 分区的最后 64 字节读取这个尾部，所以镜像大小必须等于手机的 boot 分区大小。默认按 64 MiB 生成（Google GKI 镜像的大小），boot 分区更大的手机用 `fastboot flash boot` 刷入后会直接停在 fastboot。

这类手机有两种做法：

- 刷 AnyKernel3 包。它在手机上解包当前的 boot，只替换内核，分区大小和头部信息都保留原厂的。
- 在「Android 内核构建-自定义」里填写 `boot 分区大小`（原厂 boot.img 的文件大小，单位字节）和 `boot.img 头部安全补丁级别`（原厂 boot.img 的值），重新构建后再用 fastboot 刷。

这两项只对 Android 13 及以上的 boot*.img 生效，不影响 AnyKernel3 包。

---

## 🧪 伪装 `/proc/config.gz`（Stock Config）

这是一个进阶技巧，不需要在工作流里手动开关。  
构建时会自动检测 `config/stock_defconfig` 是否存在：存在则应用，不存在则跳过。

使用方法：
1. 确保设备当前是官方 ROM + 官方内核。
2. 获取设备上的 `/proc/config.gz`（可在手机端或电脑端操作）。
3. 解压后重命名为 `stock_defconfig`，上传到仓库 [`config/`](../config/) 目录并提交（可直接在手机端完成）。

构建流程会自动：
- 复制到内核源码：`$KERNEL_ROOT/common/arch/arm64/configs/stock_defconfig`
- 在 `$KERNEL_ROOT/common/kernel/Makefile` 中将 `$(obj)/config_data` 规则从 `$(KCONFIG_CONFIG)` 切换为 `arch/arm64/configs/stock_defconfig`
- 使编译产物中的 `/proc/config.gz` 更贴近你的官方内核配置

---

<div align="center">

[⬅ 返回 README](../README.md) · [English](advanced-features-en.md)

</div>
