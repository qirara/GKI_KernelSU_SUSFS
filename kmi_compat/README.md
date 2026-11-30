# 按原厂内核对齐 KMI

刷入新月度分支的 GKI 内核后，原厂 vendor 模块如果报
`disagrees about version of symbol`，第一阶段 init 会崩溃，手机反复重启。
构建时填写 `kmi_baseline_ref`（原厂 `uname -r` 里 `-g` 后面的 12 位哈希），
`restore_stock_kmi.py` 会把下面几处定义恢复成原厂内核的源码，编译出的 CRC 与原厂自然一致；
模块加载器不做任何放宽，所有符号照常严格校验。构建结束时 `scripts/kmi_crc_check.py`
拿本次导出的 CRC 与原厂 `abi.stg` 逐个核对，有任何不同即判构建失败。

## 为什么会不一致

GKI 在同一个 KMI 代号内承诺符号 CRC 不变，但 Google 会批准个别 KMI 变更，记录在
`gki/aarch64/abi.stg.allowed_breaks`。审批只看各厂商在 `gki/aarch64/symbols/` 里登记的符号清单：
清单里没登记、却实际引用了这些符号的模块，不在审批考虑之内。

以 POCO F9 Ultra（songyuan，高通 canoe，原厂 `6.12.69-android16-6-g0d80ee00f747`）为例，
原厂内核到 `android16-6.12-2026-09` 之间只有 5 个符号 CRC 改变，全部是上述批准过的变更：

| 符号 | 变更（分支） | 登记的符号清单 | 本机谁在用 |
| --- | --- | --- | --- |
| `devm_tegra_memory_controller_get` | NVIDIA 为 Tegra238/264 改了 `struct tegra_mc`、`tegra_mc_soc`、`tegra_mc_ops`（2026-06） | 仅 nvidia | 原厂 `arm_smmu.ko` |
| `tegra_mc_probe_device` | 同上 | 仅 nvidia | 原厂 `arm_smmu.ko` |
| `tegra_mc_get_carveout_info` | 同上 | 仅 nvidia | 小米源码中无引用 |
| `__traceiter_android_vh_handle_data_error` | dm-verity vendor hook 参数改为设备名、摘要、盐值等（2026-09） | 仅 galaxy | 小米源码中无引用 |
| `__traceiter_android_vh_handle_metadata_error` | 同上 | 仅 galaxy | 小米源码中无引用 |

高通平台的 `arm_smmu.ko` 来自高通/小米自己的内核树，不是 GKI 模块。小米官方开源
（Xiaomi_Kernel_OpenSource `songyuan-w-oss`）的 `drivers/iommu/arm/arm-smmu/modules.bzl`
把上游的 `arm-smmu-nvidia.c` 无条件编进 `arm_smmu.ko`，其中调用了
`devm_tegra_memory_controller_get` 和 `tegra_mc_probe_device`。这段代码只在
`nvidia,tegra194/234-smmu` 节点上运行，在高通设备上永远不会执行，但模块加载时仍要求符号 CRC 一致。
这两个符号只登记在 nvidia 清单里，所以 Google 批准变更时没有考虑到高通设备。

dm-verity 的两个 hook 由三星（galaxy 清单）使用。注册 hook 的模块只引用 `__tracepoint_*`，
它的 CRC 没变，模块能加载，但出现 dm-verity 校验错误时会以新参数调用按旧原型编写的回调。
小米源码里没有使用它们，恢复原型是为了让全部 CRC 与原厂一致、不留隐患。

小米开源记录的 ACK 基线是 `android16-6.12-2025-12_r6`（`android/ACK_SHA`），该提交的 abi.stg 与原厂内核
0d80ee00f747 共有的 9774 个符号 CRC 完全相同，`mc.h`、`dmv_debug.h`、`drivers/memory/tegra/`
也与原厂一致，说明原厂 vendor 模块看到的就是这一版定义。

## 恢复了什么

- `tegra_mc`：`include/soc/tegra/mc.h` 与整个 `drivers/memory/tegra/` 换成原厂版本
  （删除原厂没有的 `tegra238.c`、`tegra264.c`、`tegra264-bwmgr.h`）。GKI 内核因此不含
  Tegra238/264 内存控制器支持，以及 2026-06 之后 NVIDIA EMC 驱动的修复；tegra MC 驱动只匹配
  `nvidia,tegra*-mc` 节点，对非 Tegra 设备没有功能影响。树里其他引用 `soc/tegra/mc.h` 的代码
  在两个版本间没有改动，也没有用到新增的接口。
- `dmv_debug`：`include/trace/hooks/dmv_debug.h` 换成原厂版本；`drivers/md/dm-verity-target.c`
  去掉 FEC 纠错前新增的两次 hook 调用，纠错失败后的两次调用改回原厂参数
  `(v, block, io, data, want_digest)` / `(v, block, io, want_digest)`。dm-verity 的校验与纠错逻辑不变。

只有原厂与当前源码不同时才处理；原厂与目标分支相同（例如 2026-03）时什么也不做。
原厂内核与目标分支的 `BRANCH` 或 `KMI_GENERATION` 不同（例如 LTS 的 KMI 代号 7）时直接报错，
这种组合无法靠对齐解决。

## 验证

- 本地用 clang 18 + gki_defconfig 分别编译原厂源码、2026-09 原样、2026-09 恢复后的
  `drivers/memory/tegra/`、`drivers/android/vendor_hooks.o`、`drivers/md/dm-verity-target.o`：
  恢复后 1967 个共有导出符号的 CRC 与原厂逐个相同（原样时 7 个不同），两个 `__traceiter`
  的 CRC 与原厂 abi.stg 中的数值完全一致。
- 每次构建的「核对原厂内核符号 CRC」步骤输出 `kmi_crc_mismatch=0` 才算通过。

`kmi-crc-diff.yml` 可在刷机前对比任意分支与原厂内核，并列出变化符号所属的厂商清单和
allowed_breaks 记录。
