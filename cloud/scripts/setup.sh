#!/usr/bin/env bash
# Første opsætning på VM'en (køres af cloud-init, kan også køres i hånden).
#   sudo ./scripts/setup.sh <fqdn> <offentlig-ip> <acme-email>
# Kan køres igen uden at overskrive passwords der allerede findes.
set -euo pipefail

FQDN="${1:?fqdn mangler}"
IP="${2:?ip mangler}"
EMAIL="${3:?email mangler}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
S="$ROOT/secrets"
APP_UID=10001      # brugeren ingest og dashboard kører som
MQ_UID=1883        # brugeren Mosquitto-containeren kører som

cd "$ROOT"
mkdir -p "$S/mosquitto"
chmod 700 "$S"

# Lange tilfældige passwords. Ingen skal huske dem, de skal bare være
# umulige at gætte, fordi port 8883 er åben for hele internettet.
gen() { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-32; }
for name in mqtt_robot1_password mqtt_operator_password mqtt_ingest_password flask_secret_key grafana_admin_password; do
  [[ -f "$S/$name" ]] || { gen > "$S/$name"; echo "[setup] lavede $name"; }
done

cat > .env <<EOF
DOMAIN=$FQDN
PUBLIC_IP=$IP
ACME_EMAIL=$EMAIL
EOF

# Certifikater (CA laves kun første gang)
bash ./scripts/make_certs.sh "$FQDN" "$IP"

# Mosquittos password-fil. mosquitto_passwd gemmer kun et salted hash.
docker run --rm -v "$S/mosquitto:/m" eclipse-mosquitto:2 sh -c "
  mosquitto_passwd -b -c /m/passwd robot1   '$(cat "$S/mqtt_robot1_password")' &&
  mosquitto_passwd -b    /m/passwd operator '$(cat "$S/mqtt_operator_password")' &&
  mosquitto_passwd -b    /m/passwd ingest   '$(cat "$S/mqtt_ingest_password")'"

# Rettigheder: hver container kan kun læse det den skal bruge
chown -R $MQ_UID:$MQ_UID "$S/mosquitto"
chmod 700 "$S/mosquitto"; chmod 600 "$S/mosquitto"/*
chown root:root "$S/ca" "$S/ca/ca.key" "$S/mqtt_robot1_password"
chmod 600 "$S/ca/ca.key" "$S/mqtt_robot1_password"; chmod 644 "$S/ca/ca.crt"
chmod 711 "$S/ca"
chown $APP_UID:$APP_UID "$S/mqtt_operator_password" "$S/mqtt_ingest_password" "$S/flask_secret_key"
chmod 600 "$S/mqtt_operator_password" "$S/mqtt_ingest_password" "$S/flask_secret_key"
chown 472:0 "$S/grafana_admin_password"; chmod 600 "$S/grafana_admin_password"   # 472 = grafana

# Start det hele
docker compose up -d --build
docker compose ps
echo
echo "[setup] Færdig. Opret første dashboard-bruger med:"
echo "  docker compose exec dashboard python manage_users.py add <navn> --role operator"
echo "[setup] Info til robotgruppen: sudo ./scripts/handoff.sh"
