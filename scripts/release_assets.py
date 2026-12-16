"""Release 资产稳定文件名清单：CI 与 download.html 的唯一来源"""

ASSETS = {
    "MusicAggregator-windows-x64.zip": "桌面版 Windows 64位（解压后运行 MusicAggregator.exe）",
    "MusicAggregator-macos-x64.zip": "桌面版 macOS Intel",
    "MusicAggregator-macos-arm64.zip": "桌面版 macOS Apple Silicon (M1/M2/M3/M4)",
    "MusicAggregator-linux-x64.AppImage": "桌面版 Linux (AppImage)",
    "MusicAggregator-linux-x64.deb": "桌面版 Linux (deb)",
    "MusicAggregator-android.apk": "安卓版（内嵌本地服务端，无需联网你的服务器）",
}


def latest_url(name):
    return f"https://github.com/liudongyan13701205717-source/music-player/releases/latest/download/{name}"


if __name__ == "__main__":
    for n in ASSETS:
        print(n)
