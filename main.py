"""
视频自动化剪辑主入口

用法：
  python main.py <参考视频路径> [--output-dir <工作目录>]

流程：
  1. 创建当日工作文件夹，复制参考视频
  2. 镜头检测 + 关键帧提取 → recipe.json
  3. 素材匹配 → matches.json
  4. 视频合成 → remix.mp4
"""

import argparse
import json
import shutil
from datetime import date
from pathlib import Path

from config import WORK_DIR, FINAL_DIR
from steps.scene_detect import detect_scenes
from steps.match_materials import match_materials
from steps.compose_video import compose_video


def main():
    parser = argparse.ArgumentParser(description="视频自动化剪辑工具")
    parser.add_argument("reference", help="参考视频路径")
    parser.add_argument("--output-dir", "-o", help="输出目录（默认: work/YYYY-MM-DD）")
    parser.add_argument("--skip-detect", action="store_true", help="跳过镜头检测，使用已有 recipe.json")
    parser.add_argument("--skip-match", action="store_true", help="跳过素材匹配，使用已有 matches.json")
    args = parser.parse_args()

    # ── 准备目录 ──
    if args.output_dir:
        work_dir = Path(args.output_dir)
    else:
        today = date.today().isoformat()
        work_dir = WORK_DIR / today

    work_dir.mkdir(parents=True, exist_ok=True)
    print(f"工作目录: {work_dir}\n")

    # ── 复制参考视频 ──
    ref_path = Path(args.reference)
    if not ref_path.exists():
        print(f"[ERROR] 参考视频不存在: {ref_path}")
        return 1

    ref_copy = work_dir / f"reference-{date.today().isoformat()}{ref_path.suffix}"
    if not ref_copy.exists():
        shutil.copy2(str(ref_path), str(ref_copy))
        print(f"参考视频: {ref_copy}")

    recipe_path = work_dir / "recipe.json"
    matches_path = work_dir / "matches.json"

    # ── Step 1: 镜头检测 ──
    if not args.skip_detect:
        print("=" * 50)
        print("Step 1: 镜头检测")
        print("=" * 50)
        recipe = detect_scenes(str(ref_copy), str(work_dir))
        print()
    else:
        with open(recipe_path, "r", encoding="utf-8") as f:
            recipe = json.load(f)
        print(f"Step 1: 跳过检测，使用已有 recipe.json ({len(recipe['scenes'])} 个镜头)\n")

    # ── Step 2: 素材匹配 ──
    if not args.skip_match:
        print("=" * 50)
        print("Step 2: 素材匹配")
        print("=" * 50)
        match_result = match_materials(str(recipe_path), str(work_dir))
        print()
    else:
        with open(matches_path, "r", encoding="utf-8") as f:
            match_result = json.load(f)
        print(f"Step 2: 跳过匹配，使用已有 matches.json\n")

    # ── Step 3: 视频合成 ──
    print("=" * 50)
    print("Step 3: 视频合成")
    print("=" * 50)
    output_path = work_dir / "remix.mp4"
    compose_video(str(recipe_path), str(matches_path), str(output_path))
    print()

    # ── 完成 ──
    summary = match_result.get("summary", {})
    print("=" * 50)
    print(">> 流程总结")
    print("=" * 50)
    print(f"  参考视频: {ref_copy.name}")
    print(f"  镜头数量: {recipe['total_duration']:.1f}s → {len(recipe['scenes'])} 个镜头")
    print(f"  匹配结果: {summary.get('matched', '?')}/{summary.get('total_scenes', '?')} 匹配成功")
    if summary.get("missing", 0):
        print(f"  缺素材: {summary['missing']} 个镜头")
    print(f"  输出视频: {output_path}")
    print(f"  工作目录: {work_dir}/")

    # 如果有缺素材，给出提示
    missing = match_result.get("missing", [])
    if missing:
        print(f"\n[WARN] 有 {len(missing)} 个镜头缺素材，建议:")
        print(f"  1. 往 assets/ 中添加更多素材后重新运行")
        print(f"  2. 或用 --skip-detect --skip-match 跳过前两步，只重新合成")
        print(f"  3. 或手动替换 material/ 中的素材后重新合成")

    # 提示如何导出到 final
    print(f"\n[INFO] 确认满意后，将视频移到 final/ 目录存档:")
    print(f"     mv {output_path} {FINAL_DIR}/")


if __name__ == "__main__":
    main()