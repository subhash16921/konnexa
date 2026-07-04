# Connecting to Konnexa PostgreSQL (VS Code Extension)

Use the **PostgreSQL** extension in VS Code (or Codespaces). Fill in the fields as shown below for each environment.

---

## Step 1 — Add your IP to the firewall

The servers only accept connections from known IPs. Run this once when your public IP changes (e.g. after a Codespace restart):

```bash
# Find your current outbound IP
MY_IP=$(curl -s https://api.ipify.org)
echo "My IP: $MY_IP"

# Add it to DEV (repeat --subscription swap for SVT / PRD)
az postgres flexible-server firewall-rule create \
  --subscription AZ-SUB-KONNEXA-DEV \
  --resource-group rg-konnexa-dev \
  --server-name psql-konnexa-dev \
  --name "devaccess-$(date +%Y%m%d)" \
  --start-ip-address "$MY_IP" \
  --end-ip-address "$MY_IP"
```

---

## Step 2 — Get the password from Key Vault

```bash
# DEV
az keyvault secret show \
  --subscription AZ-SUB-KONNEXA-DEV \
  --vault-name kv-konnexa-dev \
  --name postgres-admin-password \
  --query value -o tsv

# SVT
az keyvault secret show \
  --subscription AZ-SUB-KONNEXA-SVT \
  --vault-name kv-konnexa-svt \
  --name postgres-admin-password \
  --query value -o tsv

# PRD
az keyvault secret show \
  --subscription AZ-SUB-KONNEXA-PRD \
  --vault-name kv-konnexa-prd \
  --name postgres-admin-password \
  --query value -o tsv
```

---

## Step 3 — Connection parameters

### DEV

| Field | Value |
|---|---|
| Server Name | `psql-konnexa-dev.postgres.database.azure.com` |
| Authentication Type | Password |
| User Name | `konnexaadmin` |
| Password | *(from Key Vault — see Step 2)* |
| Database Name | `konnexa` |
| Port | `5432` |
| SSL Mode | Require |

### SVT

| Field | Value |
|---|---|
| Server Name | `psql-konnexa-svt.postgres.database.azure.com` |
| Authentication Type | Password |
| User Name | `konnexaadmin` |
| Password | *(from Key Vault — see Step 2)* |
| Database Name | `konnexa` |
| Port | `5432` |
| SSL Mode | Require |

### PRD

| Field | Value |
|---|---|
| Server Name | `psql-konnexa-prd.postgres.database.azure.com` |
| Authentication Type | Password |
| User Name | `konnexaadmin` |
| Password | *(from Key Vault — see Step 2)* |
| Database Name | `konnexa` |
| Port | `5432` |
| SSL Mode | Require |

---

## Troubleshooting

**"Connection refused" / timeout**  
Your IP is not in the firewall allowlist. Re-run Step 1. Codespace IPs change on every restart.

**"password authentication failed"**  
Re-fetch the password from Key Vault (Step 2) — copy it exactly, no trailing newline.

**"SSL connection is required"**  
Set SSL Mode to **Require** in the extension. The servers enforce SSL and reject plain-text connections.

**"database does not exist"**  
Use `konnexa` as the database name (lowercase). The extension sometimes defaults to `postgres`.

---

## Local development

The local stack (Docker Compose) uses a plain Postgres container — no firewall, no SSL, no Key Vault.

```
Server:   localhost
Port:     5432
User:     postgres
Password: postgres
Database: konnexa
```
