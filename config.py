"""项目配置：路径、输出参数、匹配参数"""

from pathlib import Path

# 项目根目录
ROOT = Path(__file__).parent

# 目录结构
ASSETS_DIR = ROOT / "assets"      # 素材库
WORK_DIR = ROOT / "work"          # 工作区
FINAL_DIR = ROOT / "final"        # 成品

# 视频输出参数
OUTPUT_WIDTH = 1080
OUTPUT_HEIGHT = 1920
OUTPUT_FPS = 60

# 镜头检测参数
SCENE_THRESHOLD = 0.3            # 场景切换敏感度（0-1，越小越敏感）
MIN_SCENE_DURATION = 0.5         # 最小镜头时长（秒），过滤太短的镜头

# 素材匹配参数
MATCH_CONFIDENCE_THRESHOLD = 0.6 # 最低置信度，低于此值标记为"缺素材"

# 合成参数
TRANSITION_DURATION = 0.15       # 转场时长（秒）
MAX_FRAME_DURATION = 10.0        # 单镜头最大时长（秒）

# ── FFmpeg 路径自动发现 ──

def find_ffmpeg() -> str:
    """
    自动查找系统中的 FFmpeg 可执行文件。

    搜索顺序：
      1. imageio-ffmpeg 包自带的二进制（pip 安装，最推荐）
      2. 系统 PATH 中的 ffmpeg
    """
    # 方式1：imageio-ffmpeg 自带
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        pass

    # 方式2：系统 PATH
    import shutil
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        return ffmpeg

    raise RuntimeError(
        "FFmpeg not found. Install via:\n"
        "  pip install imageio-ffmpeg\n"
        "or add ffmpeg.exe to system PATH."
    )


FFMPEG_PATH = find_ffmpeg()