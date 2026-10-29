#!/usr/bin/env bash
set -euo pipefail

mkdir -p media

for i in 1 2 3; do
  frequency=$((180 + i * 40))

  ffmpeg -hide_banner -nostdin -y \
    -f lavfi -i "testsrc2=size=640x360:rate=30:duration=2" \
    -f lavfi -i "sine=frequency=${frequency}:duration=2" \
    -map 0:v:0 \
    -map 1:a:0 \
    -c:v libx264 \
    -preset ultrafast \
    -crf 28 \
    -pix_fmt yuv420p \
    -c:a aac \
    -ar 48000 \
    -ac 2 \
    -shortest \
    "media/synthetic-${i}.mp4"
done

echo "Generated synthetic media in ./media"
