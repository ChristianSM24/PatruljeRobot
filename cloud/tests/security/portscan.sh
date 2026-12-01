#!/usr/bin/env bash
# Portscanning af VM'en udefra. Køres fra egen laptop, ikke fra VM'en.
#   ./tests/security/portscan.sh <offentlig-ip> <fqdn>
# Forventet: 22 (kun fra vores IP), 80, 443 og 8883 åbne. Alt andet filtered.
set -u
IP="${1:?ip}"; FQDN="${2:?fqdn}"

echo "== 1) Hvilke porte svarer? (de 1000 mest brugte + vores egne)"
nmap -Pn -sT -p 1-1024,1883,3000,8000,8883,9090,9100,9101,3306 "$IP"

echo "== 2) TLS-versioner og ciphers på MQTT og HTTPS"
nmap -Pn --script ssl-enum-ciphers -p 8883,443 "$FQDN"

echo "== 3) Certifikatet på 8883 (skal være udstedt af vores CA)"
echo | openssl s_client -connect "$FQDN:8883" -servername "$FQDN" -CAfile secrets/ca/ca.crt 2>/dev/null \
  | grep -E "subject=|issuer=|Verify return code"

echo "== 4) TLS 1.1 skal afvises"
echo | openssl s_client -connect "$FQDN:8883" -tls1_1 2>&1 | grep -qiE "alert|error|no protocols" \
  && echo "OK: TLS 1.1 afvist" || echo "FEJL: TLS 1.1 blev accepteret"

echo "== 5) HTTP-headers på dashboardet"
curl -sI "https://$FQDN/login" | grep -iE "strict-transport|content-security|x-frame|x-content-type|set-cookie"
