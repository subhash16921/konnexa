#!/usr/bin/env bash
# Run once per environment to create the Terraform remote state storage.
# Usage: ./bootstrap.sh <dev|svt|prd>
#
# Prerequisites:
#   az login (or az login --use-device-code)
#   Contributor role on the target subscription

set -euo pipefail

ENV="${1:-}"
if [[ -z "$ENV" ]]; then
  echo "Usage: $0 <dev|svt|prd>"
  exit 1
fi

case "$ENV" in
  dev)
    SUBSCRIPTION_ID="74e375ce-88a0-48ce-aac2-d804d22eb3f4"
    RESOURCE_GROUP="AZ-RG-TFSTATE-KONNEXA-DEV"
    STORAGE_ACCOUNT="aztfstknxdev"
    ;;
  svt)
    SUBSCRIPTION_ID="f12dd743-3f61-4bdd-89ba-b8fc163af107"
    RESOURCE_GROUP="AZ-RG-TFSTATE-KONNEXA-SVT"
    STORAGE_ACCOUNT="aztfstknxsvt"
    ;;
  prd)
    SUBSCRIPTION_ID="88dfa5ae-acc2-4a89-be06-5040ea3d0cb5"
    RESOURCE_GROUP="AZ-RG-TFSTATE-KONNEXA-PRD"
    STORAGE_ACCOUNT="aztfstknxprd"
    ;;
  *)
    echo "Unknown environment: $ENV. Must be dev, svt, or prd."
    exit 1
    ;;
esac

LOCATION="northindia"
CONTAINER_NAME="tfstate"

echo "==> Bootstrapping Terraform state for: $ENV"
echo "    Subscription : $SUBSCRIPTION_ID"
echo "    Resource group: $RESOURCE_GROUP"
echo "    Storage account: $STORAGE_ACCOUNT"
echo ""

az account set --subscription "$SUBSCRIPTION_ID"

echo "==> Creating resource group..."
az group create \
  --name "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --output none

echo "==> Creating storage account..."
az storage account create \
  --name "$STORAGE_ACCOUNT" \
  --resource-group "$RESOURCE_GROUP" \
  --location "$LOCATION" \
  --sku Standard_LRS \
  --kind StorageV2 \
  --min-tls-version TLS1_2 \
  --allow-blob-public-access false \
  --output none

echo "==> Creating blob container..."
az storage container create \
  --name "$CONTAINER_NAME" \
  --account-name "$STORAGE_ACCOUNT" \
  --auth-mode login \
  --output none

echo ""
echo "Done. Backend config for $ENV:"
echo ""
echo '  terraform {'
echo '    backend "azurerm" {'
echo "      resource_group_name  = \"$RESOURCE_GROUP\""
echo "      storage_account_name = \"$STORAGE_ACCOUNT\""
echo "      container_name       = \"$CONTAINER_NAME\""
echo '      key                  = "konnexa.tfstate"'
echo '    }'
echo '  }'
