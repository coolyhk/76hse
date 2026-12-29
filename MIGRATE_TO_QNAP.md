# Migrating HK Property Pulse from GCP VM to QNAP NAS

Your `docker-compose.yml` and Caddy stack are 100% portable. Follow these steps before your GCP trial credit expires (**recommended reminder date: 2027-01-10**):

## 1. Export Consistent Bundle on the GCP VM
SSH into your GCP VM:
```bash
gcloud compute ssh hk-property-pulse-vm --zone=asia-east2-a
cd ~/hk-property-pulse
bash deploy/export_for_nas.sh
```
This runs `PRAGMA wal_checkpoint(TRUNCATE);` + an online SQLite `.backup()`, verifies `PRAGMA integrity_check = ok`, and creates `~/hk-property-pulse/hk-property-pulse-qnap-migration.tar.gz` (including `data/hk_property.db`, code, `docker-compose.yml`, and `deploy/Caddyfile`, while excluding `.venv`/`node_modules`).

## 2. Download the Archive to Your Local Machine
```bash
gcloud compute scp hk-property-pulse-vm:~/hk-property-pulse/hk-property-pulse-qnap-migration.tar.gz . --zone=asia-east2-a
```
*(Also copy `~/hk-property-pulse/deploy/.env.caddy` if you want to reuse the exact same domain and Basic Auth hash.)*

## 3. Stop or Delete the GCP VM to Prevent Billing
Once you confirm the archive downloaded cleanly:
```bash
# Option A: Stop VM (keeps disk for small storage cost)
gcloud compute instances stop hk-property-pulse-vm --zone=asia-east2-a

# Option B: Delete VM completely ($0 ongoing compute/disk charges)
gcloud compute instances delete hk-property-pulse-vm --zone=asia-east2-a
```

## 4. Deploy on QNAP Container Station
1. Copy `hk-property-pulse-qnap-migration.tar.gz` to your QNAP shared folder (e.g., `/share/Container/hk-property-pulse`) and extract:
   ```bash
   tar -xzf hk-property-pulse-qnap-migration.tar.gz -C /share/Container/
   cd /share/Container/hk-property-pulse
   ```
2. Create `deploy/.env.caddy` (or copy from GCP):
   - For **LAN-only** access (no public HTTPS needed), change `{$SITE_DOMAIN}` in `deploy/Caddyfile` to `:8080` and map `"8080:8080"` on the `caddy` service (or expose `frontend` directly on `"3000:3000"`).
   - For **external HTTPS via DuckDNS**, point your router's port forwarding `80/443 -> QNAP LAN IP` (or run DuckDNS cron on QNAP) and keep `deploy/.env.caddy` unchanged.
3. Launch the exact same Compose stack via SSH or Container Station → **Applications → Create**:
   ```bash
   docker compose up -d --build
   ```
4. Verify `http://<QNAP-IP>` (or your DuckDNS URL) loads all 70 estates and historical data intact!
