"""图标预处理：把设计稿的 PNG 转成可直接上线的资源。

输入：1536x1536、RGB 白底、右下角带「元宝 AI 生成」水印
输出：透明背景、裁掉多余留白、按主体居中、缩放到 128px、RGBA PNG

为什么必须做这几步
------------------
1. **去水印**：右下角有生成工具的水印，直接上线会带别人家的版权标识。
2. **转透明**：源文件是 RGB（无alpha 通道），放进界面会是白色方块，
   与圆角/阴影卡片冲突。
3. **裁主体**：源图里图标只占画布约 14%-60%，其余是空白。
   不裁的话界面里图标会显得很小很小，必须靠 font-size硬撑。
4. **缩放**：1536px 的 PNG 单个 60-590KB，17 个一起会让首屏多加载数 MB。
   缩到 128px 后每个 2-6KB，且在 2x 屏上依然清晰。

用法：
    python scripts/prep_icons.py
"""
from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
from PIL import Image

SRC = Path(r"D:\已下载音乐\图标\医疗安全问答图标包")
DST = Path(__file__).resolve().parent.parent / "frontend" / "src" / "assets" / "icons"

#站点 Logo：来自剪贴板截图，同样是白底无透明通道
LOGO_SRC = Path(
    r"C:\Users\chenrunyu\.workbuddy\clipboard-images"
    r"\clipboard-2026-10-19T07-07-37-839Z-fa4a61cf.png"
)
LOGO_DST = Path(__file__).resolve().parent.parent / "frontend" / "public" / "logo.png"
# Logo 用途：favicon(32px) 与 导航条(22~40px)，64px 足够覆盖 2x 屏
LOGO_SIZE = 64

OUT_SIZE = 128        # 输出边长；界面里最大用到 64px，128 足够覆盖 2x 屏
# 水印区域（源图坐标系，1536x1536）。实测 17 张图的水印位置一致，
# 且与图标本体完全不重叠（本体最大 y 到 988，水印从 1418 才开始）。
WATERMARK_BOX = (1300, 1300, 1536, 1536)
# 白底判定阈值：大于它视为背景
BG_THRESH = 245


def remove_watermark(arr: np.ndarray) -> np.ndarray:
    """把水印区域直接涂成纯白，后续裁剪会连同空白一起去掉。"""
    x0, y0, x1, y1 = WATERMARK_BOX
    arr[y0:y1, x0:x1] = 255
    return arr


def to_alpha(img: Image.Image) -> Image.Image:
    """白底转透明：把背景像素的 alpha 置0，**RGB 原样保留**。

    ★ 关键实现要点 ★
    第一版写错了：用``alpha = 255 - 亮度``，再把 RGB 和 alpha 一起写回。
    结果**所有像素的 RGB 都被按新 alpha 改写过**，饱和的紫 #7C5CFF
    被削成了 #C0BCD8 之类的浅紫，图标看起来褪色、发灰。
    （实测：处理后的 shield.png 与源图颜色明显不一致。）

    正确做法是构造 alpha 通道后，用 ``Image.putalpha`` 单独替换，
    RGB 一个字节都不动 —— 这样图标颜色与设计稿完全一致。
    """
    arr = np.array(img.convert("RGB")).astype(np.uint8)
    lum = arr.mean(axis=2)
    # 只对「接近纯白」的背景做透明化：中间调与主体保持不透明，
    # 否则抗锯齿边缘会发虚。
    alpha = np.where(lum >= BG_THRESH, 0, 255).astype(np.uint8)
    out = Image.fromarray(arr)
    out.putalpha(Image.fromarray(alpha))
    return out


def crop_and_center(img: Image.Image, canvas: int = OUT_SIZE) -> Image.Image:
    """裁掉外围透明留白，按主体 bbox 居中缩放到 canvas。

    保持 1:1 且视觉居中——直接按 bbox 裁会让图标大小不一，
    比如 Close 的 bbox 很大而 Menu 很小，同一排里就大小不齐。
    """
    bbox = img.getbbox()
    if not bbox:
        return img.resize((canvas, canvas), Image.LANCZOS)
    cropped = img.crop(bbox)

    # 等比缩放：主体最大边占画布 88%，四周留 6% 呼吸空间
    inner = int(canvas * 0.88)
    scale = inner / max(cropped.size)
    new_size = (
        max(1, round(cropped.width * scale)),
        max(1, round(cropped.height * scale)),
    )
    cropped = cropped.resize(new_size, Image.LANCZOS)

    out = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    out.paste(cropped, ((canvas - new_size[0]) // 2, (canvas - new_size[1]) // 2),
               cropped)
    return out


def prep_logo() -> None:
    """处理站点 Logo：白底转透明 → 裁主体 → 等比缩放 → 存到 public/logo.png。

    ★ 关键：必须保持原始宽高比 ★
    素材是 652x561 的横向构图（胶囊斜放）。若先塞进正方形画布再裁剪，
    等于强行压成 1:1，胶囊两端会被挤圆、整体变形（实测踩过）。
    正确做法是直接在原图上裁 bbox，然后按比例把**长边**缩到 LOGO_SIZE。
    """
    if not LOGO_SRC.is_file():
        print(f"[提示] 未找到 Logo 源文件，跳过：{LOGO_SRC}")
        return

    src = Image.open(LOGO_SRC).convert("RGB")
    img = to_alpha(src)
    bbox = img.getbbox()
    if not bbox:
        print("  [警告] Logo 内容为空，跳过")
        return
    out = img.crop(bbox)

    scale = LOGO_SIZE / max(out.size)
    out = out.resize(
        (max(1, round(out.width * scale)), max(1, round(out.height * scale))),
        Image.LANCZOS,
    )

    LOGO_DST.parent.mkdir(parents=True, exist_ok=True)
    out.save(LOGO_DST, "PNG", optimize=True)
    ratio = out.width / out.height
    print(f"  Logo -> {LOGO_DST.name}  {out.size}（比例 {ratio:.2f}，原图 "
          f"{src.width}x{src.height}）  {LOGO_DST.stat().st_size // 1024}KB")


def main() -> int:
    if not SRC.is_dir():
        print(f"[错误] 找不到图标源目录: {SRC}")
        return 1

    DST.mkdir(parents=True, exist_ok=True)
    # 旧的 resources/ 是 Element Plus SVG 方案留下的，这里不删，
    # 确认不再被引用后可以手动清掉。

    files = sorted(SRC.glob("*.png"))
    if not files:
        print(f"[错误] {SRC} 下没有 png")
        return 1

    print(f"处理 {len(files)} 个图标 -> {DST}\n")
    print(f"{'文件名':<28}{'原始':<12}{'去水印后bbox':<20}{'输出':<10}体积")
    total_in = total_out = 0

    for f in files:
        img = Image.open(f).convert("RGB")
        arr = np.array(img).copy()
        remove_watermark(arr)
        cleaned = Image.fromarray(arr)

        # 记录去水印后的主体 bbox，便于核对是否裁到了图标
        mask = (np.array(cleaned) < BG_THRESH).any(axis=2)
        if mask.any():
            ys, xs = np.where(mask)
            bbox_txt = f"{xs.max()-xs.min()}x{ys.max()-ys.min()}"
        else:
            bbox_txt = "empty"

        out = crop_and_center(to_alpha(cleaned))

        # 文件名去掉序号前缀：01_Menu.png -> menu.png（保持可读的语义名）
        stem = f.stem
        name = stem.split("_", 1)[-1] if "_" in stem else stem
        out_path = DST / f"{name.lower()}.png"
        out.save(out_path, "PNG", optimize=True)

        total_in += f.stat().st_size
        total_out += out_path.stat().st_size
        print(f"{f.name:<28}{f'{img.width}x{img.height}':<12}{bbox_txt:<20}"
              f"{f'{OUT_SIZE}x{OUT_SIZE}':<10}{out_path.stat().st_size // 1024}KB")

    print(f"\n合计: {total_in // 1024}KB -> {total_out // 1024}KB "
          f"(减少 {100 - total_out * 100 // max(total_in, 1)}%)")
    print(f"输出目录: {DST}")

    print("\n处理站点 Logo")
    prep_logo()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())