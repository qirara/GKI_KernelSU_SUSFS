#!/usr/bin/env python3
"""让原厂 arm_smmu.ko 能在 android16-6.12-2026-06 及之后的源码上加载。

2026-06 起 NVIDIA 为 Tegra264 修改了 struct tegra_mc / tegra_mc_soc（include/soc/tegra/mc.h），
devm_tegra_memory_controller_get、tegra_mc_probe_device、tegra_mc_get_carveout_info
三个符号的 CRC 因此改变。高通机型原厂的 arm_smmu.ko 内置 arm-smmu-nvidia，引用了这三个符号，
加载时报 "disagrees about version of symbol"，第一阶段 init 崩溃，手机反复重启。
这几个函数只在 NVIDIA 硬件上调用，所以在模块加载器里只对它们接受原厂（2026-03 及更早）的 CRC，
其余符号照常严格校验。

用法: tegra_mc_crc_compat.py <内核 common 目录> [允许清单输出文件]
源码仍是旧布局时什么也不做。
"""
import pathlib
import re
import sys

# 原厂（android16-6.12，KMI_GENERATION=6，2026-03 及更早）abi.stg 中的 CRC
STOCK_CRCS = {
    "devm_tegra_memory_controller_get": 0x67B44AE8,
    "tegra_mc_probe_device": 0x016DA55A,
    "tegra_mc_get_carveout_info": 0x340CDADC,
}

MARKER = "KMI_COMPAT_TEGRA_MC"


def patch_gotos(body):
    """在 check_version() 每个 "goto bad_version;" 之前放行原厂 CRC。

    android16-6.12 的 check_version() 有两处跳转：扩展 modversions 循环里比较
    *version_ext.crc，普通 __versions 循环里比较 versions[i].crc。
    根据跳转前最近一次出现的 CRC 表达式决定传哪个值，认不出来就返回 None。
    """
    exprs = ("*version_ext.crc", "versions[i].crc")
    patched = []
    out = []
    last = 0
    for m in re.finditer(r"^(\t+)goto bad_version;\n", body, re.M):
        before = body[last:m.start()]
        hits = [(before.rfind(e), e) for e in exprs if e in before]
        if not hits:
            return None, patched
        expr = max(hits)[1]
        indent = m.group(1)
        out.append(before)
        out.append(f"{indent}if (kmi_compat_crc_ok(symname, {expr}))\n{indent}\treturn 1;\n")
        out.append(m.group(0))
        patched.append(expr)
        last = m.end()
    if not patched:
        return None, patched
    out.append(body[last:])
    return "".join(out), patched


def main():
    root = pathlib.Path(sys.argv[1])
    allow_out = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
    mc_h = root / "include/soc/tegra/mc.h"
    version_c = root / "kernel/module/version.c"

    if not mc_h.exists() or "struct tegra_mc_intmask" not in mc_h.read_text():
        print("tegra MC 头文件仍是原厂布局，不需要兼容补丁")
        return 0

    src = version_c.read_text()
    if MARKER not in src:
        func = re.search(r"\nint check_version\(", src)
        if not func:
            print("::error title=tegra 兼容补丁失败::kernel/module/version.c 中找不到 check_version()")
            return 1
        body_end = src.find("\n}\n", func.end())
        body = src[func.end():body_end]
        new_body, patched = patch_gotos(body)
        if new_body is None or "versions[i].crc" not in patched:
            print("::error title=tegra 兼容补丁失败::check_version() 结构与预期不同，请人工检查")
            return 1
        table = "\n".join(
            f'\t{{ "{name}", 0x{crc:08x} }},' for name, crc in STOCK_CRCS.items()
        )
        helper = f"""
/*
 * {MARKER}: android16-6.12-2026-06 changed struct tegra_mc and
 * struct tegra_mc_soc for Tegra264, which changed the CRCs of the Tegra memory
 * controller exports below. Stock vendor arm_smmu.ko on Qualcomm phones links
 * against them through arm-smmu-nvidia but only calls them on NVIDIA hardware,
 * so accept exactly the pre-2026-06 CRCs for these symbols and nothing else.
 */
static const struct {{
	const char *name;
	unsigned long crc;
}} kmi_compat_tegra_mc[] = {{
{table}
}};

static bool kmi_compat_crc_ok(const char *symname, unsigned long crc)
{{
	size_t i;

	for (i = 0; i < ARRAY_SIZE(kmi_compat_tegra_mc); i++) {{
		if (crc == kmi_compat_tegra_mc[i].crc &&
		    !strcmp(symname, kmi_compat_tegra_mc[i].name)) {{
			pr_info("module: accepting pre-2026-06 CRC for %s\\n", symname);
			return true;
		}}
	}}
	return false;
}}
"""
        src = src[: func.start()] + helper + src[func.start(): func.end()] + new_body + src[body_end:]
        if "#include <linux/kernel.h>" not in src:
            src = src.replace("#include <linux/module.h>", "#include <linux/kernel.h>\n#include <linux/module.h>", 1)
        version_c.write_text(src)
        print(f"已在模块加载器中为 tegra MC 符号接受原厂 CRC（{len(patched)} 处校验：{', '.join(patched)}）：" + ", ".join(STOCK_CRCS))
    else:
        print("tegra MC 兼容补丁已存在，跳过")

    if allow_out:
        allow_out.write_text("\n".join(STOCK_CRCS) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
