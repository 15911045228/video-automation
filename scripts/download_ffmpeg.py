"""
FFmpeg download helper - tries multiple mirrors for users in China.
"""

import os
import shutil
import zipfile
import platform
from pathlib import Path
from urllib.request import Request, urlopen


FFMPEG_SOURCES = [
    {
        "url": "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
        "type": "zip",
        "binary_path": "ffmpeg-*/bin/ffmpeg.exe",
    },
    {
        "url": "https://ghproxy.com/https://github.com/GyanD/codexffmpeg/releases/download/8.1.1/ffmpeg-8.1.1-essentials_build.zip",
        "type": "zip",
        "binary_path": "ffmpeg-8.1.1-essentials_build/bin/ffmpeg.exe",
    },
    {
        "url": "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
        "type": "zip",
        "binary_path": "ffmpeg-master-latest-win64-gpl/bin/ffmpeg.exe",
    },
]


def find_ffmpeg() -> Path | None:
    """Check if ffmpeg is in system PATH."""
    ffmpeg_path = shutil.which("ffmpeg")
    if ffmpeg_path:
        return Path(ffmpeg_path)
    return None


def download_with_progress(url: str, dest: Path, timeout: int = 60):
    """Download file with progress display."""
    req = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    })
    print(f"  Connecting: {url[:80]}...")
    resp = urlopen(req, timeout=timeout)
    total = int(resp.headers.get("Content-Length", 0))
    downloaded = 0
    chunk_size = 8192

    with open(dest, "wb") as f:
        while True:
            chunk = resp.read(chunk_size)
            if not chunk:
                break
            f.write(chunk)
            downloaded += len(chunk)
            if total > 0:
                pct = downloaded * 100 // total
                print(f"\r  {pct}% ({downloaded // 1024 // 1024}MB/{total // 1024 // 1024}MB)", end="")
    print()


def install_ffmpeg():
    """Download and install FFmpeg."""
    # Check if already installed
    existing = find_ffmpeg()
    if existing:
        print(f"[OK] FFmpeg found: {existing}")
        os.system(f'"{existing}" -version')
        return True

    print("[WARN] FFmpeg not found in PATH, trying to download...")

    if platform.system() == "Windows":
        install_dir = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "ffmpeg"
    else:
        install_dir = Path.home() / ".local" / "bin"

    install_dir.mkdir(parents=True, exist_ok=True)

    for source in FFMPEG_SOURCES:
        url = source["url"]
        zip_path = install_dir / "ffmpeg.zip"

        try:
            download_with_progress(url, zip_path, timeout=120)
        except Exception as e:
            print(f"  [FAIL] Download failed: {e}")
            continue

        try:
            print(f"  Extracting...")
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(install_dir)
            zip_path.unlink()

            extracted = list(install_dir.glob("ffmpeg-*/bin/ffmpeg.exe"))
            if extracted:
                ffmpeg_exe = extracted[0]
                target = install_dir / "ffmpeg.exe"
                shutil.copy2(str(ffmpeg_exe), str(target))
                print(f"[OK] Installed: {target}")
                print(f"  Add to PATH: {install_dir}")
                return True

        except Exception as e:
            print(f"  [FAIL] Extraction failed: {e}")
            continue

    print("\n[FAIL] All mirrors failed. Install manually:")
    print("  1. Download from: https://ffmpeg.org/download.html")
    print("  2. Extract and add bin/ to PATH")
    print("  3. Verify: ffmpeg -version")
    return False


if __name__ == "__main__":
    install_ffmpeg()