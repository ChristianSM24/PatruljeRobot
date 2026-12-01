# Cloud-delen (mappen cloud/)

Cloud-delen af patruljerobotten: MQTT-broker med TLS, ingest-service, dashboard med login og monitoring. Alt kører på én Linux-VM i Azure, som Terraform opretter.

```
Robot (mobilt hotspot)
   │  MQTT over TLS, port 8883, login robot1
   ▼
┌──────────────── Azure VM (NSG: 22 kun admin-IP, 80, 443, 8883) ────────────────┐
│  mosquitto ──TLS──> ingest ──> SQLite + billeder (/data)                        │
│      ▲                              │                                           │
│      └──TLS── dashboard (Flask) <───┘     node-exporter ─> Prometheus ─> Grafana │
│                   ▲                       (kun 127.0.0.1, SSH-tunnel)            │
│                 Caddy (HTTPS, Let's Encrypt)                                    │
└──────────────────────────────────────▲──────────────────────────────────────────┘
                                       │ HTTPS 443
                               Operatør / viewer i browseren
```

| Mappe | Indhold |
|---|---|
| `terraform/` | RG, VNet, Subnet, NSG, statisk Public IP med DNS-navn, NIC, VM + cloud-init |
| `mosquitto/config/` | `mosquitto.conf` (kun TLS-listener) og `acl` |
| `scripts/` | `setup.sh` (secrets, certifikater, start), `make_certs.sh`, `handoff.sh` |
| `ingest/` | Læser `patrol/robot1/#`, validerer og gemmer i SQLite, `/metrics` til Prometheus |
| `dashboard/` | Flask-dashboard med login, roller, CSRF, billeder og kommandoer |
| `caddy/` | Reverse proxy med automatisk HTTPS |
| `monitoring/` | Prometheus, alarmregler og Grafana-datakilde |
| `tests/` | Unit-tests, sikkerhedstests mod brokeren, Playwright E2E og portscanning |

## 1. Oprettelse

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # udfyld
terraform init
terraform apply
```
Efter 3-5 minutter kører alt. Tjek med `ssh azureuser@<ip>` og `sudo cloud-init status --wait`.

Opret dashboard-brugere:
```bash
cd /opt/patruljerobot/cloud
docker compose exec dashboard python manage_users.py add <navn> --role operator
docker compose exec dashboard python manage_users.py add <navn> --role viewer
```
Info til robotgruppen: `sudo ./scripts/handoff.sh`

## 2. Test

```bash
pip install -r tests/requirements.txt
pytest tests/unit -v                                    # lokalt, uden Azure
pytest tests/security -v                                # mod brokeren i Azure (se env-variabler i filen)
pytest tests/e2e --browser firefox                      # Playwright mod dashboardet
./tests/security/portscan.sh <ip> <fqdn>                # nmap + TLS-tjek
```
Falsk robot: `python test_interfaces.py --mqtt --listen-user operator --listen-pass '<pw>'` fra robot-repoet.

Dashboard lokalt med testdata: `./scripts/make_certs.sh localhost 127.0.0.1 && python dashboard/dev_server.py`

## 3. Opdatering

```bash
ssh azureuser@<ip>
cd /opt/patruljerobot/cloud && git pull && docker compose up -d --build
```
Nyt servercertifikat (fx ny IP): `sudo ./scripts/make_certs.sh <fqdn> <ip> && sudo chown -R 1883:1883 secrets/mosquitto && docker compose restart mosquitto`. CA'en ændres ikke, så robotten behøver ikke en ny `ca.crt`.

## 4. Fjernelse

```bash
cd terraform && terraform destroy
```

## Monitoring

Prometheus og Grafana er ikke åbne på internettet. Brug en SSH-tunnel:
```bash
ssh -L 3000:localhost:3000 -L 9090:localhost:9090 azureuser@<ip>
```
Grafana: http://localhost:3000 (admin / password i `secrets/grafana_admin_password`).
