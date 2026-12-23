#!/bin/bash
# Read-only operational checks. Run as root on the Xstream host.
set -euo pipefail
export LC_ALL=C
test "$(id -u)" = 0
/usr/sbin/sshd -t
SSH_CONNECTION=${SSH_CONNECTION:-127.0.0.1}
settings=$(/usr/sbin/sshd -T -C "user=root,host=localhost,addr=${SSH_CONNECTION%% *}")
for option in 'pubkeyauthentication yes' 'passwordauthentication no' \
    'kbdinteractiveauthentication no' 'authenticationmethods publickey'; do
    grep -Fxq "$option" <<<"$settings"
done
grep -Eq '^permitrootlogin (prohibit-password|without-password)$' <<<"$settings"
echo "OK SSH public key only"
for unit in ssh fail2ban xstream-input xstream-platform-routing xstream-platform-edge \
    xstream.socket xstream.service xstream-platform-api-v04; do
    systemctl is-active --quiet "$unit"
done
for unit in fail2ban xstream-input xstream.socket xstream.service; do
    systemctl is-enabled --quiet "$unit"
done
fail2ban-client status sshd >/dev/null
fail2ban-client get sshd actions | grep -q nftables
nft --check -f /etc/xstream-input.nft
rules=$(nft list chain inet xstream_input input)
for part in 'policy drop' 'tcp dport 22' 'ct original proto-dst 80 ' 'ct original proto-dst 443 '; do
    grep -Fq "$part" <<<"$rules"
done
echo "OK fail2ban and input firewall"
test "$(ss -Hlnt '( sport = :80 )' | awk '{print $4}')" = '127.0.0.1:80'
pid=$(systemctl show -p MainPID --value xstream)
test "$(ps -o user= -p "$pid" | xargs)" = xstream
grep -Eq '^NoNewPrivs:[[:space:]]+1$' "/proc/$pid/status"
for cap in CapEff CapBnd; do
    grep -Eq "^$cap:[[:space:]]+0+$" "/proc/$pid/status"
done
test "$(systemctl show -p ProtectSystem --value xstream)" = strict
nsenter -t "$pid" -m -- runuser -u xstream -- sh -ec '
    cd /opt/xstream
    for p in /etc app vendor data; do test ! -w "$p"; done
    for p in data/private data/segcache data/sessions; do test -w "$p"; done
'
echo "OK loopback, UID, capabilities and filesystem"
cd /opt/xstream
venv-sec/bin/python -m pip check
runuser -u xstream -- venv-sec/bin/python -B - <<'PY'
import ssl
from importlib.metadata import version
from pathlib import Path
from vendor.portal_client import SSL_CTX
for dep in ("brotli", "aiohttp"):
    pin = dep + "==" + version(dep)
    assert pin in Path("requirements.txt").read_text().splitlines(), dep
    print(pin)
assert SSL_CTX.check_hostname and SSL_CTX.verify_mode == ssl.CERT_REQUIRED
PY
for url in http://127.0.0.1/api/health http://127.0.0.1:8094/api/v1/health; do
    curl --max-time 12 -fsS -o /dev/null "$url"
done
echo "OK resolver and API"
