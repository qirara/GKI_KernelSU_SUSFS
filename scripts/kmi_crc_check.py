#!/usr/bin/env python3
"""对比本次构建导出的符号 CRC 与原厂内核 ABI 定义（abi.stg）中的 CRC。

原厂 vendor 模块按原厂内核的 CRC 编译。任何一个它用到的符号 CRC 不同，
加载时都会报 "disagrees about version of symbol" 并被拒绝，第一阶段 init 随即崩溃重启。

abi.stg 收录了原厂 GKI 内核（vmlinux）和 GKI 模块（system_dlkm）导出的全部符号，
原厂模块能用到的符号都在其中，所以全部一致就说明原厂模块不会因 CRC 拒绝加载。
vmlinux.symvers 只含 vmlinux 的导出；GKI 模块的导出要再传入 Module.symvers 才能核对，
否则只能列出、无法判断是否缺失。

用法: kmi_crc_check.py <vmlinux.symvers> <原厂 abi.stg> [--module-symvers 文件 ...] [--strict]
"""
import argparse
import re
import sys


def load_stg(path):
    text = open(path, encoding="utf-8").read()
    crcs = {}
    for block in re.findall(r"elf_symbol \{(.*?)\n\}", text, re.S):
        name = re.search(r'\n\s*name: "([^"]+)"', block)
        crc = re.search(r"\n\s*crc: (0x[0-9a-f]+)", block)
        if name and crc:
            crcs[name.group(1)] = int(crc.group(1), 16)
    return crcs


def load_symvers(path):
    crcs = {}
    for line in open(path, encoding="utf-8"):
        parts = line.rstrip("\n").split("\t")
        if len(parts) >= 2 and parts[0].startswith("0x"):
            crcs[parts[1]] = int(parts[0], 16)
    return crcs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("symvers", help="vmlinux.symvers")
    ap.add_argument("baseline_stg", help="原厂内核源码中的 abi.stg")
    ap.add_argument("--module-symvers", nargs="*", default=[], help="Module.symvers（含 GKI 模块导出）")
    ap.add_argument("--strict", action="store_true", help="有 CRC 不一致时返回非零")
    args = ap.parse_args()

    base = load_stg(args.baseline_stg)
    vmlinux = load_symvers(args.symvers)
    modules = {}
    for path in args.module_symvers:
        modules.update(load_symvers(path))
    if not base or not vmlinux:
        print(f"::error title=KMI 核对失败::读取符号失败（原厂 {len(base)} 个，本次 {len(vmlinux)} 个）")
        return 1

    ours = dict(modules)
    ours.update(vmlinux)
    changed = sorted(s for s in base if s in ours and base[s] != ours[s])
    absent = sorted(s for s in base if s not in ours)
    from_modules = sum(1 for s in base if s not in vmlinux and s in modules)

    print(f"原厂符号 {len(base)} 个；本次 vmlinux 导出 {len(vmlinux)} 个，GKI 模块导出 {len(modules)} 个")
    print(f"逐个核对 {len(base) - len(absent)} 个（其中 GKI 模块导出 {from_modules} 个）：CRC 不同 {len(changed)} 个")
    for s in changed:
        where = "vmlinux" if s in vmlinux else "GKI 模块"
        print(f"  不同 {s}（{where}）: 原厂 0x{base[s]:08x}，本次 0x{ours[s]:08x}")

    if modules:
        print(f"原厂有而本次没有 {len(absent)} 个")
        for s in absent[:200]:
            print(f"  缺少 {s}")
    else:
        print(f"未提供 Module.symvers：{len(absent)} 个原厂符号不在 vmlinux 中（通常由 GKI 模块导出），未核对")

    print(f"kmi_crc_mismatch={len(changed)} kmi_missing={len(absent) if modules else 'unknown'} kmi_checked={len(base) - len(absent)}")
    if absent and modules:
        # 原厂 GKI 模块（system_dlkm）在 AnyKernel3 刷入时保持不变，仍会导出它们自己的符号；
        # abi.stg 不记录符号来自哪个文件，所以这里只提示，不判失败。
        print(f"::warning title=有原厂符号本次没有导出::{len(absent)} 个（{', '.join(absent[:6])}{' 等' if len(absent) > 6 else ''}），"
              "若由原厂 GKI 模块导出则不受影响，否则用到它们的原厂模块会报 Unknown symbol")
    if changed:
        level = "error" if args.strict else "warning"
        print(f"::{level} title=KMI 与原厂不兼容::{len(changed)} 个符号的 CRC 与原厂不同"
              f"（{', '.join(changed[:6])}{' 等' if len(changed) > 6 else ''}），用到它们的原厂模块会拒绝加载")
        return 1 if args.strict else 0
    print(f"::notice title=KMI 核对通过::{len(base) - len(absent)} 个原厂符号的 CRC 与本次构建全部一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
