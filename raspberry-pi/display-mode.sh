#!/bin/sh
# Apply the configured HDMI mode inside the existing X11 session.
mode=$(cat "${IPS_DISPLAY_MODE_FILE:-/run/ips-display-mode}" 2>/dev/null || printf auto)
case "$mode" in
  720p60) size=1280x720 ;;
  1080p60) size=1920x1080 ;;
  *) exit 0 ;;
esac
query=$(xrandr --query 2>/dev/null) || exit 0
output=$(printf '%s\n' "$query" | awk '
  $2 == "connected" && $1 ~ /^HDMI-/ {
    if ($3 == "primary") { print $1; found=1; exit }
    if (!first) first=$1
  }
  END { if (!found && first) print first }')
[ -n "$output" ] || exit 0
printf '%s\n' "$query" | awk -v mode="$size" '$1 == mode {found=1} END {exit !found}' || exit 0
xrandr --output "$output" --mode "$size" --rate 60 2>/dev/null ||
  logger -t ips-display-mode "Could not apply $mode to $output; keeping current mode"
exit 0
