#!/usr/bin/env bash
# Samler det robotgruppen skal bruge. Udskriver til skærmen, gemmer ikke noget.
#   sudo ./scripts/handoff.sh
# Passwords skal gives videre via en sikker kanal (fx delt Bitwarden-vault
# eller en krypteret besked), ikke i en almindelig gruppechat eller mail.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$ROOT/.env"
S="$ROOT/secrets"

cat <<EOF
==================== Til robotgruppen ====================
Broker (DNS):   $DOMAIN
Broker (IP):    $PUBLIC_IP
Port:           8883 (kun TLS)
CA-certifikat:  $S/ca/ca.crt   (offentlig fil, må gerne sendes frit)
Dashboard:      https://$DOMAIN

Brugere:
  robot1   / $(cat "$S/mqtt_robot1_password")
  operator / $(cat "$S/mqtt_operator_password")

config_local.py på robotten:
  USE_STUB_MQTT = False
  MQTT_HOST = "$DOMAIN"      # brug navnet, ikke IP'en
  MQTT_PORT = 8883
  MQTT_USERNAME = "robot1"
  MQTT_PASSWORD = "<robot1-password>"
  MQTT_TLS_CA = "ca.crt"

Test uden robot:
  python test_interfaces.py --mqtt --listen-user operator --listen-pass '<operator-password>'
==========================================================
EOF
