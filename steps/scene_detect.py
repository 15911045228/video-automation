"""
镜头检测模块

核心思路：
  用 OpenCV 逐帧比较前后帧的差异，差异超过阈值就认为是一个新镜头。
  这是最直接、最轻量的场景切换检测方法，不依赖机器学习。

流程：
  1. 读取视频，逐帧计算帧间差异（HSV 直方图差异 + 像素差异）
  2. 差异超过阈值 → 标记为镜头切换点
  3. 过滤太短的镜头（< MIN_SCENE_DURATION）
  4. 为每个镜头提取中间帧作为关键帧
  5. 输出 recipe.json：镜头列表 + 音轨信息
"""

import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

from config import SCENE_THRESHOLD, MIN_SCENE_DURATION, FFMPEG_PATH


def detect_scenes(video_path: str, output_dir: str) -> dict:
    """
    检测视频中的镜头切换点。

    返回：
    {
        "video_path": "xxx",
        "total_duration": 30.0,
        "scenes": [
            {
                "index": 0,
                "start_time": 0.0,
                "end_time": 3.5,
                "duration": 3.5,
                "keyframe_path": "work/xxx/video_clips/scene_000.jpg"
            },
            ...
        ]
    }
    """
    video_path = Path(video_path)
    output_dir = Path(output_dir)
    clips_dir = output_dir / "video_clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"无法打开视频: {video_path}")

    fps = cap.get(cv2.CAP_PROP_FPS)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    total_duration = total_frames / fps
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    print(f"  视频信息: {width}x{height}, {fps:.2f}fps, {total_frames}帧, {total_duration:.1f}s")

    # ── 第1步：遍历视频，检测镜头切换 ──
    # 用两种指标综合判断：
    #   a) 颜色直方图差异（HSV）：对光照变化更鲁棒
    #   b) 像素灰度差异：对快速动作更敏感

    scenes = []
    frame_indices = []  # 每个镜头的关键帧索引

    ret, prev_frame = cap.read()
    if not ret:
        raise ValueError("无法读取视频第一帧")

    # 转 HSV 用于直方图对比
    prev_hsv = cv2.cvtColor(prev_frame, cv2.COLOR_BGR2HSV)
    prev_gray = cv2.cvtColor(prev_frame, cv2.COLOR_BGR2GRAY)

    scene_start = 0.0
    scene_start_frame = 0
    last_cut = 0

    frame_idx = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame_idx += 1

        # 每隔 2 帧检测一次（性能优化），但用插值精度
        if frame_idx % 2 != 0:
            continue

        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        # ── 指标A：直方图差异 ──
        hist_diff = _histogram_diff(prev_hsv, hsv)

        # ── 指标B：像素差异 ──
        pixel_diff = _pixel_diff(prev_gray, gray)

        # 综合得分（加权平均）
        combined_diff = 0.6 * hist_diff + 0.4 * pixel_diff

        # 超过阈值 → 镜头切换
        if combined_diff > SCENE_THRESHOLD:
            current_time = frame_idx / fps
            duration = current_time - scene_start

            # 过滤太短的镜头
            if duration >= MIN_SCENE_DURATION:
                keyframe_idx = (scene_start_frame + frame_idx) // 2
                keyframe_path = clips_dir / f"scene_{len(scenes):03d}.jpg"

                _save_keyframe(video_path, keyframe_idx, keyframe_path)

                scenes.append({
                    "index": len(scenes),
                    "start_time": round(scene_start, 3),
                    "end_time": round(current_time, 3),
                    "duration": round(duration, 3),
                    "keyframe_path": str(keyframe_path),
                })
                frame_indices.append(keyframe_idx)

            scene_start = current_time
            scene_start_frame = frame_idx

        prev_hsv = hsv
        prev_gray = gray

    # 最后一个镜头
    if frame_idx > scene_start_frame:
        current_time = frame_idx / fps
        duration = current_time - scene_start
        if duration >= MIN_SCENE_DURATION:
            keyframe_idx = (scene_start_frame + frame_idx) // 2
            keyframe_path = clips_dir / f"scene_{len(scenes):03d}.jpg"
            _save_keyframe(video_path, keyframe_idx, keyframe_path)

            scenes.append({
                "index": len(scenes),
                "start_time": round(scene_start, 3),
                "end_time": round(current_time, 3),
                "duration": round(duration, 3),
                "keyframe_path": str(keyframe_path),
            })

    cap.release()

    # ── 第2步：提取音轨（供后续参考） ──
    audio_path = output_dir / "audio.wav"
    try:
        subprocess.run([
            FFMPEG_PATH, "-y",
            "-i", str(video_path),
            "-vn",                # 去掉视频流
            "-acodec", "pcm_s16le",  # 16-bit PCM 格式
            "-ar", "44100",       # 采样率
            "-ac", "1",           # 单声道
            str(audio_path)
        ], check=True, capture_output=True, timeout=300)
        print(f"  音轨已提取: {audio_path}")
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"  音轨提取失败（不影响视频合成）: {e}")
        audio_path = None

    # ── 组装结果 ──
    recipe = {
        "video_path": str(video_path),
        "total_duration": round(total_duration, 3),
        "fps": fps,
        "width": width,
        "height": height,
        "audio_path": str(audio_path) if audio_path else None,
        "scenes": scenes,
    }

    # 保存 recipe.json
    recipe_path = output_dir / "recipe.json"
    with open(recipe_path, "w", encoding="utf-8") as f:
        json.dump(recipe, f, indent=2, ensure_ascii=False)

    print(f"\n  检测完成: {len(scenes)} 个镜头")
    print(f"  Recipe 已保存: {recipe_path}")

    return recipe


def _histogram_diff(hsv1: np.ndarray, hsv2: np.ndarray) -> float:
    """
    计算两张 HSV 图像的直方图差异。

    用 HSV 的 H（色调）和 S（饱和度）通道计算直方图，
    然后用 Bhattacharyya 距离衡量差异。
    """
    h_bins = 50
    s_bins = 60
    hist_size = [h_bins, s_bins]
    h_ranges = [0, 180]
    s_ranges = [0, 256]
    ranges = h_ranges + s_ranges
    channels = [0, 1]

    hist1 = cv2.calcHist([hsv1], channels, None, hist_size, ranges, accumulate=False)
    hist2 = cv2.calcHist([hsv2], channels, None, hist_size, ranges, accumulate=False)

    cv2.normalize(hist1, hist1, alpha=0, beta=1, norm_type=cv2.NORM_MINMAX)
    cv2.normalize(hist2, hist2, alpha=0, beta=1, norm_type=cv2.NORM_MINMAX)

    return cv2.compareHist(hist1, hist2, cv2.HISTCMP_BHATTACHARYYA)


def _pixel_diff(gray1: np.ndarray, gray2: np.ndarray) -> float:
    """
    计算两帧灰度图的像素差异。

    用归一化均方误差（MSE）衡量。
    """
    diff = cv2.absdiff(gray1, gray2)
    mse = np.mean(diff.astype(np.float32) ** 2)
    # 归一化到 [0, 1]
    normalized = min(mse / 10000.0, 1.0)
    return normalized


def _save_keyframe(video_path: Path, frame_idx: int, output_path: Path):
    """从视频中提取指定帧并保存为图片。"""
    cap = cv2.VideoCapture(str(video_path))
    cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
    ret, frame = cap.read()
    if ret:
        # 用 imdecode + imencode 支持 Unicode 路径
        success = cv2.imwrite(str(output_path), frame)
        if not success:
            # 尝试用 np.fromfile 方式
            _, buffer = cv2.imencode('.jpg', frame)
            with open(output_path, 'wb') as f:
                f.write(buffer.tobytes())
    cap.release()