#!/usr/bin/env python3
"""按原厂内核源码恢复被上游改动的 KMI 定义，让符号 CRC 与原厂自然一致。

原厂 vendor 模块按原厂内核的符号 CRC 编译。较新的 GKI 月度分支里，Google 批准过几处
KMI 变更（记录在 gki/aarch64/abi.stg.allowed_breaks），只顾及了在各厂商符号清单里登记过
这些符号的厂商；没有登记、却实际引用了这些符号的原厂模块，在新内核上会报
"disagrees about version of symbol" 并拒绝加载，第一阶段 init 随即崩溃重启。

这里不改模块加载器，而是把这几处定义恢复成原厂内核（kmi_baseline_ref）里的源码，
编译出来的 CRC 因此与原厂完全相同，模块加载器照常严格校验所有符号。

组件（只在原厂与当前源码不同时才处理）：

  tegra_mc   include/soc/tegra/mc.h + drivers/memory/tegra/
             android16-6.12-2026-06 起 NVIDIA 为 Tegra238/Tegra264 改了 struct tegra_mc、
             tegra_mc_soc、tegra_mc_ops，devm_tegra_memory_controller_get、tegra_mc_probe_device、
             tegra_mc_get_carveout_info 的 CRC 随之改变。三者只登记在 nvidia 符号清单，
             但高通平台的 arm_smmu.ko 把上游的 arm-smmu-nvidia.c 一并编进模块
             （小米 songyuan-w-oss: drivers/iommu/arm/arm-smmu/modules.bzl），引用了前两个。
             这段代码只在 nvidia,tegra194/234-smmu 节点上运行，tegra MC 驱动也只匹配
             nvidia,tegra*-mc 节点，恢复成原厂版本对非 Tegra 设备没有功能影响
             （代价是 GKI 里没有 Tegra238/264 内存控制器支持）。

  dmv_debug  include/trace/hooks/dmv_debug.h + drivers/md/dm-verity-target.c 的调用点
             android16-6.12-2026-09 改了 android_vh_handle_data_error 与
             android_vh_handle_metadata_error 两个 vendor hook 的参数，__traceiter_* 的 CRC 随之改变。
             注册这两个 hook 的模块只认 CRC 不变的 __tracepoint_*，加载时察觉不到参数变了，
             出现 dm-verity 校验错误时会以错误的参数被调用。恢复原厂原型，并把调用改回原厂的
             时机与参数（FEC 纠错失败后各调用一次）；dm-verity 的校验与纠错逻辑本身不动。

用法: restore_stock_kmi.py <内核 common 目录> <原厂源码目录> [--report 文件]
原厂源码目录只需包含上面列出的路径（工作流用稀疏检出获取）。
"""
import argparse
import pathlib
import shutil
import sys


def fail(msg):
    print(f"::error title=KMI 对齐失败::{msg}")
    sys.exit(1)


def read(path):
    return path.read_text(encoding="utf-8", errors="surrogateescape")


def write(path, text):
    path.write_text(text, encoding="utf-8", errors="surrogateescape")


def tree_files(root):
    return {p.relative_to(root).as_posix(): p for p in root.rglob("*") if p.is_file()}


def same_file(a, b):
    return a.exists() and b.exists() and a.read_bytes() == b.read_bytes()


def same_tree(a, b):
    fa, fb = tree_files(a), tree_files(b)
    return fa.keys() == fb.keys() and all(same_file(fa[k], fb[k]) for k in fa)


def restore_tree(src, dst):
    """让 dst 目录与 src 完全一致（删掉原厂没有的文件）。"""
    old, new = tree_files(dst), tree_files(src)
    for rel in sorted(old.keys() - new.keys()):
        old[rel].unlink()
        print(f"  删除 {dst.name}/{rel}（原厂没有）")
    for rel, path in sorted(new.items()):
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if not same_file(path, target):
            shutil.copyfile(path, target)
            print(f"  恢复 {dst.name}/{rel}")


# ---------------------------------------------------------------- tegra_mc

TEGRA_HEADER = "include/soc/tegra/mc.h"
TEGRA_DIR = "drivers/memory/tegra"


def tegra_mc_needed(common, base):
    if not (base / TEGRA_HEADER).exists() or not (base / TEGRA_DIR).is_dir():
        fail(f"原厂源码中缺少 {TEGRA_HEADER} 或 {TEGRA_DIR}")
    if not (common / TEGRA_HEADER).exists() or not (common / TEGRA_DIR).is_dir():
        return False
    return not (same_file(common / TEGRA_HEADER, base / TEGRA_HEADER)
                and same_tree(common / TEGRA_DIR, base / TEGRA_DIR))


def tegra_mc_restore(common, base):
    shutil.copyfile(base / TEGRA_HEADER, common / TEGRA_HEADER)
    print(f"  恢复 {TEGRA_HEADER}")
    restore_tree(base / TEGRA_DIR, common / TEGRA_DIR)


# ---------------------------------------------------------------- dmv_debug

DMV_HEADER = "include/trace/hooks/dmv_debug.h"
DMV_TARGET = "drivers/md/dm-verity-target.c"
DMV_HOOKS = ("android_vh_handle_data_error", "android_vh_handle_metadata_error")


def dmv_debug_needed(common, base):
    if not (base / DMV_HEADER).exists():
        fail(f"原厂源码中缺少 {DMV_HEADER}")
    if not (common / DMV_HEADER).exists():
        return False
    return not same_file(common / DMV_HEADER, base / DMV_HEADER)


def split_args(text):
    """按顶层逗号拆分实参。"""
    args, depth, cur = [], 0, []
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    args.append("".join(cur).strip())
    return [" ".join(a.split()) for a in args]


def find_calls(src, hook):
    """返回 (语句起点, 语句终点, 实参列表)；起点含行首缩进，终点含行尾换行。"""
    needle = f"trace_{hook}("
    pos = 0
    while (start := src.find(needle, pos)) != -1:
        i = start + len(needle)
        depth = 1
        while depth:
            if i >= len(src):
                fail(f"{DMV_TARGET} 中 {needle} 括号不配对")
            depth += {"(": 1, ")": -1}.get(src[i], 0)
            i += 1
        if not src.startswith(";", i):
            fail(f"{DMV_TARGET} 中 {needle} 后面不是语句结尾")
        line_start = src.rfind("\n", 0, start) + 1
        if src[line_start:start].strip():
            fail(f"{DMV_TARGET} 中 {needle} 不在行首，无法安全改写")
        end = i + 1
        if src.startswith("\n", end):
            end += 1
        yield line_start, start, end, split_args(src[start + len(needle):i - 1])
        pos = i


def dmv_debug_restore(common, base):
    stock_header = read(base / DMV_HEADER)
    for hook in DMV_HOOKS:
        if f"DECLARE_HOOK({hook}," not in stock_header:
            fail(f"原厂 {DMV_HEADER} 中没有 {hook}")
    if "struct dm_verity *v" not in stock_header:
        fail(f"原厂 {DMV_HEADER} 不是预期的 (struct dm_verity *v, ...) 原型")

    target = common / DMV_TARGET
    src = read(target)
    edits = []
    for hook in DMV_HOOKS:
        kept = 0
        for line_start, start, end, args in find_calls(src, hook):
            if len(args) != 10 or args[0] != "v->data_dev->name":
                fail(f"{DMV_TARGET} 中 trace_{hook}() 的参数与预期的 2026-09 原型不同：{args}")
            event = args[-1]
            if event == "DMV_ERROR_EVENT_PRE_FEC":
                # 原厂只在纠错失败后调用，纠错前的这次调用直接去掉
                edits.append((line_start, end, ""))
            elif event == "DMV_ERROR_EVENT_FEC_FAILED":
                block, data, want = args[1], args[2], args[4]
                if hook == "android_vh_handle_data_error":
                    call = f"trace_{hook}(v, {block}, io, {data}, {want});"
                else:
                    call = f"trace_{hook}(v, {block}, io, {want});"
                indent = src[line_start:start]
                edits.append((line_start, end, f"{indent}{call}\n"))
                kept += 1
            else:
                fail(f"{DMV_TARGET} 中 trace_{hook}() 的事件参数无法识别：{event}")
        if kept != 1:
            fail(f"{DMV_TARGET} 中纠错失败后的 trace_{hook}() 应恰好 1 处，实际 {kept} 处")

    for line_start, end, repl in sorted(edits, reverse=True):
        src = src[:line_start] + repl + src[end:]
    if "DMV_ERROR_EVENT_" in src:
        fail(f"{DMV_TARGET} 改写后仍引用 DMV_ERROR_EVENT_*")

    for sub in ("drivers", "include", "kernel", "fs", "security"):
        for path in (common / sub).rglob("*.[ch]"):
            if path in (target, common / DMV_HEADER):
                continue
            text = read(path)
            if "DMV_ERROR_EVENT_" in text or any(f"trace_{h}(" in text for h in DMV_HOOKS):
                fail(f"{path.relative_to(common)} 也使用了 2026-09 的 dm-verity hook 接口，需人工处理")

    write(target, src)
    shutil.copyfile(base / DMV_HEADER, common / DMV_HEADER)
    print(f"  恢复 {DMV_HEADER}")
    print(f"  改写 {DMV_TARGET}：去掉 {sum(1 for e in edits if not e[2])} 处纠错前调用，"
          f"{sum(1 for e in edits if e[2])} 处纠错失败后调用改回原厂参数")


COMPONENTS = [
    ("tegra_mc", "tegra 内存控制器（arm_smmu.ko 引用）", tegra_mc_needed, tegra_mc_restore),
    ("dmv_debug", "dm-verity vendor hook", dmv_debug_needed, dmv_debug_restore),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("common", type=pathlib.Path)
    ap.add_argument("baseline", type=pathlib.Path)
    ap.add_argument("--report", type=pathlib.Path, help="写入已恢复的组件名（逗号分隔）")
    args = ap.parse_args()

    restored = []
    for name, desc, needed, restore in COMPONENTS:
        if not needed(args.common, args.baseline):
            print(f"{name}（{desc}）：与原厂一致，不需要处理")
            continue
        print(f"{name}（{desc}）：与原厂不同，恢复为原厂源码")
        restore(args.common, args.baseline)
        restored.append(name)

    if args.report:
        args.report.write_text(",".join(restored) + "\n", encoding="utf-8")
    print(f"已恢复: {', '.join(restored) if restored else '无'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
