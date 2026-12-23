#!/usr/bin/env bash
# Run from the repository root with the HA Python environment active.
set -eu -o pipefail
fw="${1:?Supply the path to a FreeBirdWall source checkout}/runtime/firmware/components"
out=$(mktemp -d)
trap 'rm -f "$out/verify"; rmdir "$out"' EXIT
gcc -O2 -ffunction-sections -fdata-sections -I"${CJSON_INCLUDE:-/usr/include/cjson}" \
    -I"$fw"/{fw_flight,fw_screens,fw_sync,fw_text,fw_logo,qrcode}/include \
    tests/firmware/verify.c "$fw"/fw_sync/{fw_schedule,fw_sync}.c \
    "$fw"/fw_screens/fw_screens.c "$fw"/fw_text/{font5x7,vendor_charmap,fw_text}.c \
    -Wl,--gc-sections -Wl,--wrap=fw_text_draw_bg -l:libcjson.so.1 -lm -o "$out/verify"
python - "$out/verify" <<'PY'
import json
import subprocess
import sys
from datetime import datetime, timedelta

from custom_components.flightwall_swa.source import demo
from custom_components.flightwall_swa.wall import payload

for number, when in [('802','01:05'), ('3779','03:12'), ('2048','05:35')]:
    iso = '2026-12-22T'+when+'Z'
    now = datetime.fromisoformat(iso)
    data = payload(demo(now), now)
    result = json.loads(subprocess.check_output([sys.argv[1], iso], input=json.dumps(data).encode()))
    assert result['schedule'] == data
    assert result['active'] == 'SWA'+number
    lines = [line['text'] for line in result['message_screen']]
    assert lines[2] == result['active']
    assert ' '.join(lines[:2]) == data['message']
    print(' / '.join(lines))

many = [leg for day in range(10) for leg in demo(now+timedelta(days=day))]
data = payload(many, now)
result = json.loads(subprocess.check_output([sys.argv[1], iso], input=json.dumps(data).encode()))
assert len(data['legs']) == 20 and result['schedule'] == data
print('20 legs saved and read back')
PY
