#!/usr/bin/env python3
"""对比本次构建导出的符号 CRC 与原厂内核 ABI 定义（abi.stg）中的 CRC。

原厂 vendor 模块按原厂内核的 CRC 编译。任何一个它用到的符号 CRC 不同，
加载时都会报 "disagrees about version of symbol" 并被拒绝，第一阶段 init 随即崩溃重启。

用法: kmi_crc_check.py <vmlinux.symvers> <原厂 abi.stg> [--allow 符号 ...] [--strict]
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
    ap.add_argument("symvers")
    ap.add_argument("baseline_stg")
    ap.add_argument("--allow", nargs="*", default=[], help="允许 CRC 不同的符号")
    ap.add_argument("--strict", action="store_true", help="有不一致时返回非零")
    args = ap.parse_args()

    base = load_stg(args.baseline_stg)
    ours = load_symvers(args.symvers)
    if not base or not ours:
        print(f"::error title=KMI 核对失败::读取符号失败（原厂 {len(base)} 个，本次 {len(ours)} 个）")
        return 1

    changed = sorted(s for s in base if s in ours and base[s] != ours[s])
    missing = sorted(s for s in base if s not in ours)
    allowed = set(args.allow)
    bad = [s for s in changed if s not in allowed]

    print(f"原厂符号 {len(base)} 个，本次导出 {len(ours)} 个")
    print(f"CRC 不同 {len(changed)} 个（其中允许 {len(changed) - len(bad)} 个），原厂有而本次没有 {len(missing)} 个")
    for s in changed:
        tag = "允许" if s in allowed else "不同"
        print(f"  {tag} {s}: 原厂 0x{base[s]:08x}，本次 0x{ours[s]:08x}")
    for s in missing[:200]:
        print(f"  缺少 {s}")

    print(f"kmi_crc_mismatch={len(bad)} kmi_missing={len(missing)}")
    if bad:
        msg = f"{len(bad)} 个符号的 CRC 与原厂内核不同（{', '.join(bad[:6])}{' 等' if len(bad) > 6 else ''}），用到它们的原厂模块会拒绝加载"
        level = "error" if args.strict else "warning"
        print(f"::{level} title=KMI 与原厂不兼容::{msg}")
        return 1 if args.strict else 0
    print("::notice title=KMI 核对通过::本次导出的符号 CRC 与原厂内核一致")
    return 0


if __name__ == "__main__":
    sys.exit(main())
