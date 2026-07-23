# Video Automate - 视频自动化剪辑工具

自动化生成带货/混剪视频，参考爆款视频结构，从素材库中自动匹配画面，直接输出 MP4。

## 架构

```mermaid
flowchart LR
    A[参考视频] --> B[镜头检测]
    B --> C[素材匹配]
    C --> D[视频合成]
    D --> E[MP4 输出]
    F[素材库] --> C
```

## 快速开始

### 1. 安装依赖

```bash
# Python 包
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# FFmpeg（必须）
# 方案一：npm 安装
npm install -g ffmpeg-static

# 方案二：手动下载
# 从 https://ffmpeg.org/download.html 下载，解压后将 bin/ 加入 PATH
```

验证安装：

```bash
ffmpeg -version
python -c "import cv2; print('OK')"
```

### 2. 准备素材

```bash
mkdir -p assets work final
```

把素材视频放到 `assets/` 目录下（支持 .mp4/.mov/.avi/.mkv 和图片格式）。

### 3. 运行

```bash
python main.py path/to/reference.mp4
```

完整流程自动执行，输出在 `work/YYYY-MM-DD/remix.mp4`。

### 4. 分步运行（调试用）

```bash
# 第一步：只看镜头检测
python -c "from steps.scene_detect import detect_scenes; detect_scenes('work/2026-07-22/reference.mp4', 'work/2026-07-22')"

# 第二步：只看素材匹配
python -c "from steps.match_materials import match_materials; match_materials('work/2026-07-22/recipe.json', 'work/2026-07-22')"

# 跳过前两步，只重新合成（适用于微调素材后）
python main.py ref.mp4 --skip-detect --skip-match
```

## 核心设计

### 1. 镜头检测（scene_detect.py）

用 OpenCV 逐帧比较 HSV 直方图 + 像素差异，检测镜头切换点。

**为什么用两种指标？**
- 直方图差异：对光照变化鲁棒，但相同构图的连续镜头可能误判
- 像素差异：对动作变化敏感，但光照变化也会触发
- 综合加权：`0.6 * 直方图 + 0.4 * 像素`，互补不足

### 2. 素材匹配（match_materials.py）

用 HSV 颜色直方图作为特征，Bhattacharyya 距离衡量相似度。

**规则引擎：**
- 置信度 < 0.6 → 标记"缺素材"，不硬凑
- 连续 3 个镜头避免同一素材
- 相邻镜头避免重复构图

### 3. 视频合成（compose_video.py）

用 OpenCV VideoWriter 逐帧拼接。

**素材适配策略：**
- 统一缩放到 1080x1920（9:16 竖屏）
- 居中裁剪，不变形
- 素材短 → 循环播放；素材长 → 匀速采样

## 面试要点

这个项目考察以下技术能力：

| 技术点 | 体现在哪 |
|--------|---------|
| OpenCV 图像处理 | 镜头检测、直方图匹配、图像缩放裁剪 |
| 特征工程 | HSV 直方图作为视觉特征，Bhattacharyya 距离 |
| 工程架构 | 模块化设计，每步可独立运行/调试 |
| FFmpeg 集成 | 子进程调用，音轨提取 |
| 防御性编程 | 素材不存在、置信度低等异常处理 |

**升级方向（面试加分项）：**
- 用 CLIP 替代直方图 → 多模态语义匹配
- 加转场效果 → OpenCV 视频特效
- 加文案字幕 → OCR/SRT 生成
- 并行处理 → 多线程加速素材匹配

## 项目结构

```
video-automation/
├── main.py                          # 主入口
├── config.py                        # 配置参数
├── requirements.txt                 # Python 依赖
├── steps/
│   ├── scene_detect.py              # 镜头检测
│   ├── match_materials.py           # 素材匹配
│   └── compose_video.py             # 视频合成
├── scripts/
│   └── download_ffmpeg.py           # FFmpeg 下载助手
├── assets/                          # 素材库（你放素材）
├── work/YYYY-MM-DD/                 # 工作区（自动生成）
│   ├── recipe.json                  # 镜头结构
│   ├── matches.json                 # 匹配结果
│   ├── remix.mp4                    # 输出视频
│   └── video_clips/                 # 关键帧
└── final/                           # 成品归档
```

## 后续可做的优化

- [ ] 加字幕支持（SRT 嵌入）
- [ ] 加转场过渡效果
- [ ] 升级到 CLIP 语义匹配
- [ ] 加 Web 界面
- [ ] 批量处理多个参考视频