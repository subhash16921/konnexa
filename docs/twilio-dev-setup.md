# Twilio DEV environment wiring

Step-by-step guide to connect a real Twilio account to the DEV environment so voice, SMS, and WhatsApp flows end-to-end.

---

## Prerequisites

- Admin access to a Twilio account (Main or a sub-account you control).
- Azure CLI logged in (`az login`) with access to the DEV Key Vault (`kv-konnexa-dev`).
- The API deployed to DEV (Container App `ca-konnexa-api-dev`).

---

## 1. Gather Twilio credentials

Log in to [console.twilio.com](https://console.twilio.com).

For a fresh DEV org you can use the main account, or create a sub-account:

```
Project → Sub-accounts → Create sub-account → "Konnexa DEV"
```

Note the values:
| Value | Where to find it |
|---|---|
| `account_sid` | Console home → Account SID |
| `auth_token` | Console home → Auth Token |
| `phone_number` | Phone Numbers → Manage → Active numbers |

---

## 2. Push secrets to Key Vault

```bash
KV="kv-konnexa-dev"
ORG_ID="<uuid of the organization row in DEV Postgres>"

az keyvault secret set --vault-name "$KV" \
  --name "twilio-${ORG_ID}-account-sid" \
  --value "<account_sid>"

az keyvault secret set --vault-name "$KV" \
  --name "twilio-${ORG_ID}-auth-token" \
  --value "<auth_token>"
```

These names match the pattern the API uses when it reads sub-account credentials
(`twilio-{org_id}-account-sid` / `twilio-{org_id}-auth-token`).

---

## 3. Update the organization row

Set `twilio_subaccount_sid` on the org so the API knows which Twilio account to use:

```bash
# Connect to DEV Postgres (via psql or Azure Data Studio)
UPDATE organizations
SET twilio_subaccount_sid = '<account_sid>'
WHERE id = '<org_id>';
```

---

## 4. Configure the Twilio phone number webhooks

In the Twilio Console → Phone Numbers → Manage → Active numbers → pick the number:

### Voice

| Field | Value |
|---|---|
| A call comes in | Webhook |
| URL | `https://<api-fqdn>/v1/voice/inbound` |
| HTTP method | POST |
| Call status changes | `https://<api-fqdn>/v1/voice/status` |

### SMS / WhatsApp

For SMS, under the number's Messaging configuration:

| Field | Value |
|---|---|
| A message comes in | Webhook |
| URL | `https://<api-fqdn>/v1/webhooks/twilio` |
| HTTP method | POST |

For WhatsApp, go to Messaging → Senders → WhatsApp Senders and set the same webhook URL.

> The `<api-fqdn>` is the Container App ingress URL — find it with:
> ```bash
> az containerapp show -g rg-konnexa-dev -n ca-konnexa-api-dev \
>   --query "properties.configuration.ingress.fqdn" -o tsv
> ```

---

## 5. Verify the webhook signature key

The API validates every Twilio webhook using `TWILIO_AUTH_TOKEN`. Set it as an env var on the Container App (or in Key Vault — the reference is already wired):

```bash
# Quick override via CLI (secrets are managed by Key Vault references in production)
az containerapp secret set \
  -g rg-konnexa-dev \
  -n ca-konnexa-api-dev \
  --secrets "twilio-auth-token=<auth_token>"
```

---

## 6. Smoke test

### Inbound call
1. Call the Twilio number from any phone.
2. In the DEV API logs (`az containerapp logs show ...`), you should see `POST /v1/voice/inbound 200`.
3. The call record appears in the Calls page.

### Outbound call (WebRTC / softphone)
1. Log into the DEV web UI, open the softphone panel.
2. Click New Call, enter a phone number, click Dial.
3. Confirm the call record and status updates appear in real time.

### Inbound WhatsApp message
1. Send a WhatsApp message to the sandbox number (or the provisioned number if approved).
2. Check the Inbox page — the conversation should appear.

---

## 7. (Optional) Ngrok for local dev

If testing locally instead of against DEV:

```bash
ngrok http 8000
```

Use the `https://<random>.ngrok.io` URL as the webhook base in step 4.

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| 403 on webhook | Auth token mismatch — re-check `TWILIO_AUTH_TOKEN` env var |
| Key Vault `SecretNotFound` | Secret name pattern wrong or ORG_ID is wrong |
| Call records not appearing | SSE stream may not be connected — check browser console for `EventSource` errors |
| WhatsApp message not routed | `channel_accounts` row missing for the WA number |
