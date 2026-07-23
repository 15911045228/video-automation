"""
视频合成模块

核心思路：
  用 OpenCV 逐帧处理素材（缩放、裁剪），通过管道传给 FFmpeg 编码。
  这样既保留了 OpenCV 的灵活处理能力，又避开了 OpenCV 的编码问题。

流程：
  1. 读取 matches.json 和 recipe.json
  2. 按顺序处理每个镜头：读取素材，调整到目标尺寸
  3. 通过管道传给 FFmpeg 编码输出
  4. 缺素材的镜头跳过，不硬凑
"""

import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

from config import OUTPUT_WIDTH, OUTPUT_HEIGHT, OUTPUT_FPS, FFMPEG_PATH


def compose_video(recipe_path: str, matches_path: str, output_path: str):
    """
    根据匹配结果合成最终视频。

    Args:
        recipe_path: recipe.json 路径
        matches_path: matches.json 路径
        output_path: 输出视频路径（如 final/remix.mp4）
    """
    recipe_path = Path(recipe_path)
    matches_path = Path(matches_path)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # 加载数据
    with open(recipe_path, "r", encoding="utf-8") as f:
        recipe = json.load(f)
    with open(matches_path, "r", encoding="utf-8") as f:
        match_data = json.load(f)

    matches = match_data["matches"]
    missing = set(match_data["missing"])

    print(f"  合成视频: {len(matches)} 个镜头, {len(missing)} 个缺素材（将跳过）")

    # ── 第1步：收集所有素材，计算总时长 ──
    clips = []
    total_duration = 0.0

    for m in matches:
        scene_idx = m["scene_index"]
        if m["is_fallback"] or not m["matched_asset"]:
            print(f"  镜头 {scene_idx}: 缺素材，跳过")
            continue

        asset_path = Path(m["matched_asset"])
        if not asset_path.exists():
            print(f"  镜头 {scene_idx}: 素材文件不存在，跳过: {asset_path}")
            continue

        # 目标时长：参考视频对应镜头的时长
        target_duration = m["scene_duration"]

        clips.append({
            "path": asset_path,
            "target_duration": target_duration,
            "scene_index": scene_idx,
        })
        total_duration += target_duration

    if not clips:
        print("  [WARN] No available materials, cannot compose video")
        return

    print(f"  有效素材: {len(clips)} 个镜头, 预计时长: {total_duration:.1f}s")

    # ── 第2步：启动 FFmpeg 编码进程 ──
    # 通过管道接收原始 BGR24 帧，FFmpeg 负责编码为 H264
    ffmpeg_cmd = [
        str(FFMPEG_PATH),
        "-y",                          # 覆盖输出文件
        "-f", "rawvideo",              # 输入格式：原始视频
        "-vcodec", "rawvideo",
        "-s", f"{OUTPUT_WIDTH}x{OUTPUT_HEIGHT}",
        "-pix_fmt", "bgr24",           # OpenCV 默认 BGR
        "-r", str(OUTPUT_FPS),
        "-i", "-",                     # 从 stdin 读取
        "-c:v", "libx264",
        "-preset", "medium",
        "-crf", "23",
        "-pix_fmt", "yuv420p",
        "-an",                         # 无音频
        str(output_path),
    ]

    pipe = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE)
    total_frames_written = 0

    for clip in clips:
        cap = cv2.VideoCapture(str(clip["path"]))
        if not cap.isOpened():
            print(f"  [WARN] 无法打开素材: {clip['path']}")
            continue

        # 素材参数
        asset_fps = cap.get(cv2.CAP_PROP_FPS) or 30
        asset_total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        asset_duration = asset_total_frames / asset_fps if asset_fps > 0 else clip["target_duration"]

        # 计算目标帧数
        target_frames = int(clip["target_duration"] * OUTPUT_FPS)

        if asset_duration > 0:
            step = max(1, asset_total_frames / target_frames)
        else:
            step = 1

        frames_written = 0
        frame_pos = 0.0

        while frames_written < target_frames:
            read_idx = int(frame_pos)
            if read_idx >= asset_total_frames:
                # 循环播放
                frame_pos = 0.0
                read_idx = 0

            cap.set(cv2.CAP_PROP_POS_FRAMES, read_idx)
            ret, frame = cap.read()
            if not ret:
                break

            frame = _resize_frame(frame, OUTPUT_WIDTH, OUTPUT_HEIGHT)
            pipe.stdin.write(frame.tobytes())
            total_frames_written += 1
            frames_written += 1
            frame_pos += step

        cap.release()
        print(f"  镜头 {clip['scene_index']:03d}: {clip['target_duration']:.1f}s ({frames_written}帧) <- {clip['path'].name}")

    pipe.stdin.close()
    pipe.wait()

    if pipe.returncode != 0:
        raise RuntimeError(f"FFmpeg encoding failed with return code {pipe.returncode}")

    print(f"\n  [OK] 视频合成完成: {output_path}")
    print(f"  总帧数: {total_frames_written}, 实际时长: {total_frames_written / OUTPUT_FPS:.1f}s")


def _resize_frame(frame: np.ndarray, target_w: int, target_h: int) -> np.ndarray:
    """
    将帧缩放到目标尺寸。

    策略：
      1. 按比例缩放，使短边对齐目标尺寸
      2. 居中裁剪多余部分
      3. 缩放到目标尺寸

    这样不会拉伸变形，且保证画面主体在中间。
    """
    h, w = frame.shape[:2]
    target_ratio = target_w / target_h
    source_ratio = w / h

    if source_ratio > target_ratio:
        # 源画面更宽：以高度为基准
        new_h = target_h
        new_w = int(w * target_h / h)
    else:
        # 源画面更高：以宽度为基准
        new_w = target_w
        new_h = int(h * target_w / w)

    resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)

    # 居中裁剪
    x = (new_w - target_w) // 2
    y = (new_h - target_h) // 2
    cropped = resized[y:y + target_h, x:x + target_w]

    return cropped