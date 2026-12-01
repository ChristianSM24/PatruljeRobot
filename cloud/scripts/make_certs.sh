#!/usr/bin/env bash
# Laver vores egen lille CA og et servercertifikat til Mosquitto.
#   ./scripts/make_certs.sh <fqdn> <offentlig-ip>
# Robotten får kun ca.crt. ca.key bliver liggende på VM'en (chmod 600)
# og bruges kun hvis serveren skal have et nyt certifikat.
set -euo pipefail

FQDN="${1:?brug: make_certs.sh <fqdn> <ip>}"
IP="${2:?brug: make_certs.sh <fqdn> <ip>}"
DIR="$(cd "$(dirname "$0")/.." && pwd)/secrets"
CA_DIR="$DIR/ca"
MQ_DIR="$DIR/mosquitto"
mkdir -p "$CA_DIR" "$MQ_DIR"

# 1) CA - kun første gang. Laves den om, skal robotten have en ny ca.crt.
if [[ ! -f "$CA_DIR/ca.key" ]]; then
  echo "[certs] laver ny CA"
  openssl ecparam -name prime256v1 -genkey -noout -out "$CA_DIR/ca.key"
  openssl req -x509 -new -key "$CA_DIR/ca.key" -sha256 -days 3650 \
    -subj "/C=DK/O=Patruljerobot/CN=Patruljerobot Root CA" \
    -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -out "$CA_DIR/ca.crt"
fi

# 2) Servercertifikat. SAN skal indeholde både DNS-navnet (robotten),
#    IP'en (hvis nogen forbinder direkte på IP) og "mosquitto"
#    (det navn ingest og dashboard bruger inde i Docker-netværket).
echo "[certs] laver servercertifikat til $FQDN / $IP"
openssl ecparam -name prime256v1 -genkey -noout -out "$MQ_DIR/server.key"
openssl req -new -key "$MQ_DIR/server.key" \
  -subj "/C=DK/O=Patruljerobot/CN=$FQDN" -out "$MQ_DIR/server.csr"

cat > "$MQ_DIR/server.ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature,keyEncipherment
extendedKeyUsage=serverAuth
subjectAltName=DNS:$FQDN,DNS:mosquitto,IP:$IP
EOF

openssl x509 -req -in "$MQ_DIR/server.csr" -CA "$CA_DIR/ca.crt" -CAkey "$CA_DIR/ca.key" \
  -CAcreateserial -out "$MQ_DIR/server.crt" -days 825 -sha256 -extfile "$MQ_DIR/server.ext"
rm -f "$MQ_DIR/server.csr" "$MQ_DIR/server.ext"
cp "$CA_DIR/ca.crt" "$MQ_DIR/ca.crt"

openssl verify -CAfile "$CA_DIR/ca.crt" "$MQ_DIR/server.crt"
openssl x509 -in "$MQ_DIR/server.crt" -noout -ext subjectAltName
