"""
素材匹配模块

核心思路：
  用颜色直方图对比参考镜头的关键帧和素材库中的每个素材，
  找到视觉上最相似的素材进行替换。

这本质上是"以图搜图"的简化版——用 HSV 直方图作为特征向量，
用 Bhattacharyya 距离衡量相似度。

局限：
  - 只考虑颜色分布，不考虑构图、物体、语义
  - 对黑白/低饱和度视频区分度下降
  - 但如果同品类素材（比如都是拼豆产品），颜色分布是很好的特征

未来升级方向（方案 B）：
  用 CLIP embedding 替代直方图，实现语义级别的匹配。
"""

import json
import shutil
from pathlib import Path

import cv2
import numpy as np

from config import (
    ASSETS_DIR,
    MATCH_CONFIDENCE_THRESHOLD,
)


def match_materials(recipe_path: str, output_dir: str) -> dict:
    """
    从素材库中为每个镜头匹配最佳素材。

    Args:
        recipe_path: recipe.json 的路径
        output_dir: 输出目录

    Returns:
        {
            "matches": [
                {
                    "scene_index": 0,
                    "scene_start": 0.0,
                    "scene_duration": 3.5,
                    "matched_asset": "assets/product_01.mp4",
                    "confidence": 0.85,
                    "is_fallback": False,
                    "keyframe_path": "work/xxx/video_clips/scene_000.jpg"
                },
                ...
            ],
            "missing": [场景索引列表],  # 置信度低于阈值的镜头
            "summary": "匹配统计信息"
        }
    """
    recipe_path = Path(recipe_path)
    output_dir = Path(output_dir)
    material_dir = output_dir / "material"

    # 加载 recipe
    with open(recipe_path, "r", encoding="utf-8") as f:
        recipe = json.load(f)

    scenes = recipe["scenes"]
    print(f"  共 {len(scenes)} 个镜头需要匹配素材")

    # ── 第1步：读取素材库，为每个素材提取关键帧 ──
    # 素材关键帧：取每个素材视频的中间帧作为代表
    asset_files = _scan_assets(ASSETS_DIR)
    if not asset_files:
        print("  [WARN] 素材库为空，请先往 assets/ 中放入素材文件")
        return {"matches": [], "missing": list(range(len(scenes))), "summary": "素材库为空"}

    print(f"  素材库: {len(asset_files)} 个文件")

    # 提取每个素材的关键帧特征（直方图）
    asset_features = {}  # {素材路径: 直方图特征}
    for asset_path in asset_files:
        hist = _extract_asset_feature(asset_path)
        if hist is not None:
            asset_features[asset_path] = hist

    print(f"  成功提取特征: {len(asset_features)} 个素材")

    # ── 第2步：遍历每个镜头，匹配最佳素材 ──
    matches = []
    used_assets = set()  # 记录已用的素材，避免连续重复
    last_used_assets = []  # 最近3个镜头用的素材

    for scene in scenes:
        scene_idx = scene["index"]
        keyframe_path = scene["keyframe_path"]

        # 读取参考关键帧
        ref_feat = _load_keyframe_feature(keyframe_path)
        if ref_feat is None:
            matches.append({
                "scene_index": scene_idx,
                "matched_asset": None,
                "confidence": 0.0,
                "is_fallback": True,
                "keyframe_path": keyframe_path,
            })
            continue

        # 计算所有素材的相似度
        scored = []
        for asset_path, asset_feat in asset_features.items():
            # 用平均 HSV 的加权欧氏距离计算相似度
            confidence = _hsv_similarity(ref_feat, asset_feat)
            scored.append((asset_path, confidence))

        # 按置信度降序排列
        scored.sort(key=lambda x: x[1], reverse=True)

        # ── 第3步：应用规则过滤 ──
        # 规则1：避免连续3个镜头都用同一素材
        # 规则2：如果最优素材和上一镜相同，尝试用次优

        best_asset, best_confidence = scored[0]
        # 检查是否连续重复（如果最近2个镜头用了同一个素材，且还有别的选择）
        if best_asset in last_used_assets and len(scored) > 1:
            # 找一个没用过的
            for asset, conf in scored:
                if asset not in last_used_assets and conf >= MATCH_CONFIDENCE_THRESHOLD * 0.8:
                    best_asset = asset
                    best_confidence = conf
                    break

        # 更新最近使用记录
        last_used_assets.append(best_asset)
        if len(last_used_assets) > 3:
            last_used_assets.pop(0)

        is_fallback = bool(best_confidence < MATCH_CONFIDENCE_THRESHOLD)

        match_entry = {
            "scene_index": scene_idx,
            "scene_start": scene["start_time"],
            "scene_duration": scene["duration"],
            "matched_asset": str(best_asset),
            "confidence": round(float(best_confidence), 4),
            "is_fallback": is_fallback,
            "keyframe_path": keyframe_path,
        }
        matches.append(match_entry)

        # 复制素材到对应文件夹
        if not is_fallback:
            target_dir = material_dir / f"fragment{scene_idx:02d}"
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(best_asset), str(target_dir / best_asset.name))

    # ── 第4步：统计结果 ──
    missing = [m["scene_index"] for m in matches if m["is_fallback"]]
    matched_count = len(matches) - len(missing)
    avg_confidence = float(np.mean([m["confidence"] for m in matches])) if matches else 0.0

    result = {
        "matches": matches,
        "missing": missing,
        "summary": {
            "total_scenes": len(scenes),
            "matched": matched_count,
            "missing": len(missing),
            "avg_confidence": round(float(avg_confidence), 4),
        }
    }

    # 保存 matches.json
    matches_path = output_dir / "matches.json"
    with open(matches_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    print(f"\n  匹配结果: {matched_count}/{len(scenes)} 匹配成功, {len(missing)} 个缺素材")
    print(f"  平均置信度: {avg_confidence:.3f}")
    if missing:
        print(f"  缺素材镜头: {missing}")
    print(f"  Matches 已保存: {matches_path}")

    return result


def _scan_assets(assets_dir: Path) -> list:
    """扫描素材库，返回所有支持的视频/图片文件。"""
    extensions = {".mp4", ".mov", ".avi", ".mkv", ".jpg", ".jpeg", ".png"}
    files = []
    for ext in extensions:
        files.extend(assets_dir.rglob(f"*{ext}"))
    return sorted(files)


def _imread_unicode(path: str):
    """
    支持 Unicode 路径的 cv2.imread 替代方案。

    cv2.imread 在 Windows 上不支持中文路径，
    用 np.fromfile + cv2.imdecode 绕过。
    """
    arr = np.fromfile(path, dtype=np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)


def _hsv_similarity(feat1: np.ndarray, feat2: np.ndarray) -> float:
    """
    计算两个 HSV 特征向量的相似度。

    特征向量是 [H, S, V] 平均值。
    用加权欧氏距离，H（色调）权重最高。
    """
    h_diff = min(abs(feat1[0] - feat2[0]), 180 - abs(feat1[0] - feat2[0])) / 180.0
    s_diff = abs(feat1[1] - feat2[1]) / 255.0
    v_diff = abs(feat1[2] - feat2[2]) / 255.0

    # 加权：H最重，S次之，V最轻
    similarity = 1.0 - (0.6 * h_diff + 0.25 * s_diff + 0.15 * v_diff)
    return float(max(0.0, similarity))


def _extract_asset_feature(asset_path: Path) -> np.ndarray | None:
    """
    提取素材的 HSV 平均特征。

    返回 [H_mean, S_mean, V_mean] 数组。
    """
    ext = asset_path.suffix.lower()
    if ext in {".jpg", ".jpeg", ".png"}:
        img = _imread_unicode(str(asset_path))
        if img is None:
            return None
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    else:
        # 视频素材：取中间帧
        cap = cv2.VideoCapture(str(asset_path))
        if not cap.isOpened():
            return None
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if total_frames == 0:
            cap.release()
            return None
        mid_frame = total_frames // 2
        cap.set(cv2.CAP_PROP_POS_FRAMES, mid_frame)
        ret, frame = cap.read()
        cap.release()
        if not ret:
            return None
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # 返回 HSV 平均值作为特征
    return hsv.mean(axis=(0, 1))


def _load_keyframe_feature(keyframe_path: str) -> np.ndarray | None:
    """加载关键帧并提取 HSV 平均特征（支持 Unicode 路径）。"""
    img = _imread_unicode(keyframe_path)
    if img is None:
        return None
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    return hsv.mean(axis=(0, 1))