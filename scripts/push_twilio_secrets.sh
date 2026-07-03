#!/usr/bin/env bash
# Push Twilio secrets from apps/api/.env into Azure Key Vault.
# Usage: bash scripts/push_twilio_secrets.sh [kv-name]
# Default vault: kv-konnexa-dev
set -euo pipefail

KV="${1:-kv-konnexa-dev}"
ENV_FILE="$(dirname "$0")/../apps/api/.env"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "ERROR: $ENV_FILE not found" >&2
  exit 1
fi

# Load only TWILIO_* vars from the .env (ignore comments and blanks)
declare -A VARS
while IFS='=' read -r key value; do
  [[ "$key" =~ ^#.*$ || -z "$key" ]] && continue
  key="${key%%[[:space:]]*}"
  value="${value#\"}" value="${value%\"}"   # strip optional quotes
  value="${value#\'}" value="${value%\'}"
  VARS["$key"]="$value"
done < <(grep -E '^TWILIO_' "$ENV_FILE")

declare -A MAP=(
  [TWILIO_ACCOUNT_SID]=twilio-account-sid
  [TWILIO_AUTH_TOKEN]=twilio-auth-token
  [TWILIO_API_KEY_SID]=twilio-api-key-sid
  [TWILIO_API_KEY_SECRET]=twilio-api-key-secret
  [TWILIO_TWIML_APP_SID]=twilio-twiml-app-sid
  [TWILIO_FROM_NUMBER]=twilio-from-number
)

echo "Pushing Twilio secrets to Key Vault: $KV"
echo ""

for env_key in "${!MAP[@]}"; do
  kv_name="${MAP[$env_key]}"
  value="${VARS[$env_key]:-}"
  if [[ -z "$value" ]]; then
    echo "  SKIP  $env_key (not set in .env)"
    continue
  fi
  echo -n "  SET   $kv_name ... "
  az keyvault secret set --vault-name "$KV" --name "$kv_name" --value "$value" --output none
  echo "ok"
done

echo ""
echo "Done. Restart the API container app to pick up new secrets:"
echo "  az containerapp revision restart -g rg-konnexa-dev -n konnexa-api \\"
echo "    --revision \$(az containerapp revision list -g rg-konnexa-dev -n konnexa-api --query '[0].name' -o tsv)"
