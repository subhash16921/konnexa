# Twilio DEV environment wiring

Everything is automated through the API. No manual Twilio console steps needed beyond getting the master credentials into Key Vault once.

---

## How it works

```
Org registration
  └─ background task → provision_org_subaccount()
       ├─ creates Twilio sub-account under master (idempotent)
       ├─ stores sub-account auth_token in Key Vault
       └─ sets org.twilio_subaccount_sid + org.twilio_status = "active"

Admin calls POST /v1/numbers/assign
  └─ assign_number_to_org()
       ├─ locates the number on the sub-account or master (fallback for trial)
       ├─ calls Twilio API: number.update(sms_url=..., voice_url=...)
       └─ creates ChannelAccount rows (one per channel_type)
```

Webhook URLs are derived from `settings.api_base_url` — no hardcoding.

---

## Step 1 — Push master credentials to Key Vault (one-time)

```bash
KV="kv-konnexa-dev"

az keyvault secret set --vault-name "$KV" \
  --name "twilio-account-sid" \
  --value "<master account SID>"

az keyvault secret set --vault-name "$KV" \
  --name "twilio-auth-token" \
  --value "<master auth token>"
```

These map to `settings.twilio_account_sid` / `settings.twilio_auth_token`.  
The Container App already has Key Vault references for both — just populate the secrets.

---

## Step 2 — Register an org

Use the sign-up flow or call the API directly. Subaccount provisioning fires automatically as a background task. To verify:

```bash
# Poll until twilio_status = "active" (usually < 5 s)
curl -s -H "Authorization: Bearer $TOKEN" \
  https://<api-fqdn>/v1/organizations/me | jq .twilio_status
```

---

## Step 3 — Assign a phone number

The number must already exist on the master account or the org's sub-account (e.g. the Twilio trial number).

```bash
curl -X POST https://<api-fqdn>/v1/numbers/assign \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"phone_number": "+16168982171"}'
```

Response:

```json
{
  "phone_number": "+16168982171",
  "channel_types": ["sms", "voice"],
  "sms_webhook": "https://<api-fqdn>/v1/webhooks/twilio",
  "voice_webhook": "https://<api-fqdn>/v1/webhooks/twilio/voice"
}
```

To include WhatsApp (after the sender is approved in Twilio):

```bash
-d '{"phone_number": "+16168982171", "channel_types": ["sms", "voice", "whatsapp"]}'
```

---

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `twilio_status = "failed"` after registration | Master credentials missing or wrong — check Key Vault secret values |
| `POST /v1/numbers/assign` → 502 `Number not found` | Number not on master account or sub-account — confirm in Twilio console |
| Inbound call/SMS not routing | `ChannelAccount` row missing — re-run `/v1/numbers/assign`; it is idempotent |
| 403 on webhook | Auth token mismatch — Key Vault `twilio-auth-token` must be the **sub-account** token once the sub-account exists; the provisioning service stores this automatically |
