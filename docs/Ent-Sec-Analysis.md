1	# Konnexa Enterprise Security Analysis Report
     2	
     3	Date: 2026-06-20  
     4	Scope: repository review of API, web, and Azure Bicep infrastructure definitions.  
     5	Primary question: identify security vulnerabilities and verify whether deployed services use Microsoft backbone/private connectivity and Azure Private Link.
     6	
     7	## Executive summary
     8	
     9	The application has several good foundations: FastAPI route-level dependencies, SQLAlchemy parameterized query construction, bcrypt password hashing, `httpOnly` cookies in the Next.js facade, managed identity for Container Apps image pulls and Key Vault secret reads, TLS-only Redis connection strings, and Azure RBAC-enabled Key Vault.
    10	
    11	However, the current infrastructure is **not enterprise-private-network ready**. The Bicep modules do not define a virtual network, delegated subnets, private endpoints, private DNS zones, internal Container Apps environment, or `publicNetworkAccess: 'Disabled'` controls for PaaS services. As written, the platform relies primarily on public service endpoints plus Azure-level firewall/authentication controls.
    12	
    13	The most important enterprise gaps are:
    14	
    15	1. **Private Link is not enabled for any service in the current Bicep.**
    16	2. **There is no VNet integration for Container Apps or PostgreSQL.**
    17	3. **PostgreSQL uses the `0.0.0.0` Azure-services firewall sentinel instead of private access.**
    18	4. **Key Vault explicitly allows public network access.**
    19	5. **ACR is Basic SKU, which does not support private endpoints; ACR private endpoint requires Premium.**
    20	6. **Service Bus is Standard SKU; private endpoints require a Premium namespace for enterprise isolation.**
    21	7. **API and web Container Apps are publicly exposed with external ingress.**
    22	8. **The production app now requires security environment variables that the Bicep does not yet set, including a strong JWT secret and Twilio webhook validation.**
    23	
    24	## Documentation baseline used
    25	
    26	The analysis below is based on Microsoft and OWASP documentation:
    27	
    28	- Azure Private Link overview: Private Link carries service connectivity over the Azure/Microsoft backbone and avoids public internet exposure. <https://learn.microsoft.com/en-us/azure/private-link/private-link-overview>
    29	- Azure Private Link documentation: traffic between the VNet and service traverses the Microsoft backbone and avoids public internet exposure. <https://learn.microsoft.com/en-us/azure/private-link/>
    30	- Azure Container Apps private endpoint documentation: a private endpoint uses a private IP in a VNet to access Container Apps without public internet exposure. <https://learn.microsoft.com/en-us/azure/container-apps/how-to-use-private-endpoint>
    31	- Azure Container Apps networking guidance: secure workload profile environments by using internal environments and controlled ingress. <https://learn.microsoft.com/en-us/azure/container-apps/networking>
    32	- Azure Database for PostgreSQL Flexible Server private networking: private access requires VNet/subnet planning and private DNS; applications in the VNet can access the server directly. <https://learn.microsoft.com/en-us/azure/postgresql/network/concepts-networking-private>
    33	- Azure Service Bus Private Link documentation: private endpoint traffic routes privately through Azure Private Link without public IP/gateway/NAT exposure. <https://learn.microsoft.com/en-us/azure/service-bus-messaging/private-link-service>
    34	- Azure Key Vault Private Link documentation: Key Vault can be integrated with Private Link using a private endpoint and VNet. <https://learn.microsoft.com/en-us/azure/key-vault/general/private-link-service>
    35	- Azure Key Vault network security documentation: Key Vault supports network restrictions and private access patterns. <https://learn.microsoft.com/en-us/azure/key-vault/general/network-security>
    36	- Azure Container Registry private endpoint documentation: ACR private endpoints require Premium SKU. <https://learn.microsoft.com/en-us/azure/container-registry/container-registry-private-endpoints>
    37	- Azure Managed Redis Private Link documentation: Redis can use private endpoints and public network access controls. <https://learn.microsoft.com/en-us/azure/redis/private-link>
    38	- OWASP API Security Top 10 API1:2023 Broken Object Level Authorization. <https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/>
    39	- OWASP JWT testing guidance. <https://owasp.org/www-project-web-security-testing-guide/latest/4-Web_Application_Security_Testing/06-Session_Management_Testing/10-Testing_JSON_Web_Tokens>
    40	- OWASP CSRF Prevention Cheat Sheet. <https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html>
    41	
    42	## Microsoft backbone and Private Link assessment
    43	
    44	### Short answer
    45	
    46	No. Based on the current Bicep, the deployment does **not** prove that all service-to-service traffic is restricted to private Microsoft backbone paths through Private Link. Some Azure service traffic may traverse Microsoft's global network at the platform level, but that is not equivalent to enterprise Private Link/private endpoint isolation. For enterprise standards, require explicit Private Link/private endpoint or private VNet integration controls and disable public network access wherever supported.
    47	
    48	### Current service-by-service status
    49	
    50	| Service | Current configuration | Private Link/private access status | Enterprise assessment |
    51	| --- | --- | --- | --- |
    52	| Azure Container Apps environment | `Microsoft.App/managedEnvironments` without VNet infrastructure configuration. | Not private. No workload profile VNet integration or private endpoint in Bicep. | **Gap** |
    53	| API Container App | `ingress.external: true`, `allowInsecure: false`. | Public HTTPS ingress. | **Gap** unless intentionally internet-facing behind WAF/Front Door. |
    54	| Web Container App | `ingress.external: true`, `allowInsecure: false`. | Public HTTPS ingress. | **Acceptable only for public web edge**, but should sit behind WAF/Front Door for enterprise. |
    55	| PostgreSQL Flexible Server | Public server plus `allow-azure-services` firewall rule using `0.0.0.0`. | Not private. No delegated subnet or private endpoint/private DNS. | **High-priority gap** |
    56	| Azure Managed Redis | TLS client protocol and `rediss://` connection string. | Encryption enabled, but no private endpoint or public-network disablement in Bicep. | **Gap** |
    57	| Service Bus | Standard SKU, root SAS connection string stored in Key Vault. | No private endpoint; Standard tier is not the enterprise private endpoint posture. | **Gap**; use Premium + managed identity/RBAC. |
    58	| Key Vault | RBAC enabled, public network access explicitly enabled. | Not private. | **Gap** |
    59	| Azure Container Registry | Basic SKU, admin user disabled, AcrPull role assigned. | No private endpoint; ACR Private Link requires Premium. | **Gap** |
    60	| Log Analytics/Application Insights | Public ingestion endpoints by default. | No Azure Monitor Private Link Scope. | **Gap for strict private-only environments** |
    61	
    62	## Findings and recommendations
    63	
    64	### SEC-001: Tenant isolation bypass risk via organization header fallback
    65	
    66	**Severity:** Critical if enabled in production; Low if limited to tests/local development.
    67	
    68	**Observation:** Protected resource routes derive tenant scope from `get_organization_id`. A header-based tenant selector is useful for tests, but in production it can become a broken object-level authorization weakness if accepted without a verified authenticated principal.
    69	
    70	**Recommendation:** Keep the fallback disabled outside local/test and require JWT-derived tenant context in all production paths. Prefer deleting the fallback entirely and replacing tests with authenticated fixtures.
    71	
    72	**Enterprise acceptance criteria:**
    73	
    74	- No production route accepts `X-Organization-Id` as tenant authority unless it is validated against an authenticated principal and authorized membership.
    75	- Integration tests prove cross-tenant access fails.
    76	- Administrative/service-to-service flows use dedicated service principals or managed identity claims, not raw tenant headers.
    77	
    78	### SEC-002: Production JWT secret must be externally supplied and strong
    79	
    80	**Severity:** Critical.
    81	
    82	**Observation:** The application has a default JWT secret for local development. The production infrastructure currently does not inject `JWT_SECRET_KEY` into the API Container App. If production validation is enabled, the app will fail to start until a strong secret is provided.
    83	
    84	**Recommendation:** Store a generated 256-bit or stronger secret in Key Vault and reference it from the API Container App as `JWT_SECRET_KEY`. Rotate periodically and immediately on suspected compromise.
    85	
    86	**Enterprise acceptance criteria:**
    87	
    88	- `JWT_SECRET_KEY` is not committed, not a default, and not an operator-entered weak string.
    89	- Secret is stored in Key Vault and accessed via managed identity.
    90	- JWTs include issuer/audience claims and verification checks where applicable.
    90	- JWTs include issuer/audience claims and verification checks where applicable.
    91	
    92	### SEC-003: Twilio webhook validation is disabled by default and not set in Bicep
    93	
    94	**Severity:** High.
    95	
    96	**Observation:** The API setting `TWILIO_VALIDATE_WEBHOOKS` must be true in production, but the Container App module does not currently set this environment variable or inject Twilio auth token/API credentials.
    97	
    98	**Recommendation:** Set `TWILIO_VALIDATE_WEBHOOKS=true` in production and store Twilio credentials in Key Vault. Reject unsigned or invalidly signed webhook requests.
    99	
   100	**Enterprise acceptance criteria:**
   101	
   102	- Production deployment fails if webhook validation is false.
   103	- Webhook endpoint tests cover invalid, missing, and valid signatures.
   104	- Twilio auth token is stored in Key Vault and referenced through managed identity.
   105	
   106	### SEC-004: PostgreSQL is public-network reachable through Azure-services firewall sentinel
   107	
   108	**Severity:** High.
   109	
   110	**Observation:** PostgreSQL Flexible Server is deployed without private networking and includes the `0.0.0.0` firewall rule named `allow-azure-services`. This permits broad Azure-internal source reachability rather than restricting access to the application private network.
   111	
   112	**Recommendation:** Replace public access with one of the following enterprise patterns:
   113	
   114	1. PostgreSQL Flexible Server private access via delegated subnet and Private DNS zone.
   115	2. PostgreSQL Flexible Server Private Link/private endpoint where supported for the selected server mode and region.
   116	
   117	Remove the `allow-azure-services` firewall rule after private connectivity is working.
   118	
   119	**Enterprise acceptance criteria:**
   120	
   121	- PostgreSQL has no broad Azure-services firewall rule.
   122	- Public network access is disabled where supported.
   123	- DNS resolves the database FQDN to a private IP from the application VNet.
   124	- Container Apps connect from VNet-integrated subnets only.
   125	
   126	### SEC-005: Container Apps API and web ingress are public
   127	
   128	**Severity:** High for API; Medium for web if public web access is intended.
   129	
   130	**Observation:** Both Container Apps use `ingress.external: true`. `allowInsecure: false` enforces HTTPS, but the services remain public.
   131	
   132	**Recommendation:** For enterprise deployment:
   133	
   134	- Make API ingress internal/private.
   135	- Put the web app behind Azure Front Door or Application Gateway WAF.
   136	- Restrict API access to the web tier and approved service integrations.
   137	- Use Container Apps private endpoint or an internal workload profile environment where appropriate.
   138	
   139	**Enterprise acceptance criteria:**
   140	
   141	- API is not directly internet-addressable.
   142	- Public traffic terminates at WAF-enabled edge.
   143	- Private DNS and VNet routing are documented and tested.
   144	- Health endpoints expose no sensitive information.
   145	
   146	### SEC-006: Key Vault public network access is enabled
   147	
   148	**Severity:** High.
   149	
   150	**Observation:** Key Vault has RBAC enabled and soft delete enabled, which are good controls. However, `publicNetworkAccess: 'Enabled'` leaves the vault reachable through public service endpoints subject to identity authorization.
   151	
   152	**Recommendation:** Add Key Vault private endpoint, private DNS zone, and set `publicNetworkAccess: 'Disabled'` once trusted automation paths can access it privately. If CI/CD must read or write secrets, route those agents through an approved private path or use a controlled exception.
   153	
   154	**Enterprise acceptance criteria:**
   155	
   156	- Key Vault public network access disabled in production.
   157	- Private endpoint and private DNS zone configured.
   158	- RBAC least privilege enforced.
   159	- Purge protection enabled for production vaults.
   160	
   161	### SEC-007: ACR Basic SKU does not support the desired Private Link posture
   162	
   163	**Severity:** Medium to High.
   164	
   165	**Observation:** ACR admin user is disabled and managed identity has AcrPull, which is good. However, the registry is Basic SKU. Microsoft documentation states ACR private endpoints require Premium SKU.
   166	
   167	**Recommendation:** Upgrade production ACR to Premium, add a private endpoint and private DNS, and disable public network access if supported by the desired deployment workflow.
   168	
   169	**Enterprise acceptance criteria:**
   170	
   171	- ACR Premium for production.
   172	- Private endpoint configured for registry access.
   173	- Public access restricted or disabled.
   174	- CI/CD runner network path to ACR is documented.
   175	
   176	### SEC-008: Service Bus uses Standard SKU and root manage shared access key
   177	
   178	**Severity:** High.
   179	
   180	**Observation:** The Service Bus namespace is Standard SKU and stores the `RootManageSharedAccessKey` connection string in Key Vault. This creates an overly broad credential and does not align with private endpoint enterprise posture.
   181	
   182	**Recommendation:** Move production Service Bus to Premium, configure private endpoint/private DNS, disable public network access where supported, and replace root SAS usage with managed identity/RBAC or least-privilege SAS policies.
   183	
   184	**Enterprise acceptance criteria:**
   185	
   186	- No application uses `RootManageSharedAccessKey`.
   187	- Namespace access is via managed identity/RBAC or scoped SAS policy.
   188	- Premium namespace private endpoint configured.
   189	- Dead-letter queue monitoring is enabled.
   190	
   190	
   191	### SEC-009: Redis uses TLS but lacks explicit Private Link/public access controls
   192	
   193	**Severity:** Medium to High.
   194	
   195	**Observation:** Redis uses encrypted client protocol and the application uses a `rediss://` URI, which is positive. The module does not configure private endpoint, private DNS, or explicit public network access restriction.
   196	
   197	**Recommendation:** Add Redis private endpoint and private DNS. Disable public network access where supported by the selected Azure Managed Redis resource type/API version.
   198	
   199	**Enterprise acceptance criteria:**
   200	
   201	- Redis resolves to private IP from application VNet.
   202	- Public access disabled or restricted.
   203	- Redis keys stored in Key Vault or replaced with managed identity where supported.
   204	- Key rotation procedure documented.
   205	
   206	### SEC-010: Log Analytics/Application Insights are public ingestion paths
   207	
   208	**Severity:** Medium for strict private-only regulated deployments.
   209	
   210	**Observation:** The monitoring module creates Log Analytics and Application Insights but no Azure Monitor Private Link Scope.
   211	
   212	**Recommendation:** For strict private egress requirements, implement Azure Monitor Private Link Scope and route telemetry privately.
   213	
   214	**Enterprise acceptance criteria:**
   215	
   216	- Telemetry ingestion path documented.
   217	- Private Link Scope configured where required by policy.
   218	- Sensitive data redaction enforced before telemetry export.
   219	
   220	### SEC-011: Missing WAF, DDoS, NSG, UDR, and egress control design
   221	
   222	**Severity:** Medium to High depending on exposure.
   223	
   224	**Observation:** The infrastructure does not define a VNet, NSGs, route tables, NAT gateway, Azure Firewall, Application Gateway WAF, or Azure Front Door WAF.
   225	
   226	**Recommendation:** Add an explicit network architecture:
   227	
   228	- Hub/spoke or isolated application VNet.
   229	- Dedicated subnets for Container Apps environment, private endpoints, database, and shared services.
   230	- NSGs and route tables.
   231	- Azure Firewall/NAT for controlled egress.
   232	- WAF edge for public web traffic.
   233	- Private DNS zones for all private endpoints.
   234	
   235	**Enterprise acceptance criteria:**
   236	
   237	- All allowed ingress and egress flows are documented.
   238	- Default-deny egress policy exists for production.
   239	- WAF policies are enabled and monitored.
   240	- Private DNS resolution tests are automated.
   241	
   242	### SEC-012: Cookie hardening is partially complete
   243	
   244	**Severity:** Medium.
   245	
   246	**Observation:** Auth cookies use `httpOnly` and `sameSite: strict`, and should use `Secure` in production. This is strong for browser session protection.
   247	
   248	**Recommendation:** Keep `Secure` enabled in production and add CSRF tokens if any state-changing endpoint is callable by browser cookies without same-origin protections. Continue using server-side proxy routes so bearer tokens are not exposed to browser JavaScript.
   249	
   250	**Enterprise acceptance criteria:**
   251	
   252	- Auth cookies are `httpOnly`, `Secure`, and `SameSite=Strict` or an explicitly justified value.
   253	- State-changing browser endpoints have CSRF protection or a documented same-origin-only design.
   254	- Session timeout and rotation policy are documented.
   255	
   256	## Recommended target Azure architecture
   257	
   258	### Production network pattern
   259	
   260	1. Create a production VNet with at least these subnets:
   261	   - `snet-containerapps`
   262	   - `snet-private-endpoints`
   263	   - `snet-postgres` if using delegated subnet private access
   264	   - optional `snet-appgateway` or `snet-firewall`
   265	2. Deploy Container Apps into a VNet-integrated workload profile environment.
   266	3. Make the API internal-only.
   267	4. Expose only the web tier through Azure Front Door WAF or Application Gateway WAF.
   268	5. Use Private Link/private endpoints for Key Vault, ACR Premium, Redis, Service Bus Premium, PostgreSQL where applicable, and Azure Monitor if policy requires.
   269	6. Create and link private DNS zones:
   270	   - `privatelink.vaultcore.azure.net`
   271	   - ACR private DNS zones required by Azure Container Registry
   272	   - Redis private DNS zone required by selected Redis service
   273	   - Service Bus private DNS zone
   274	   - PostgreSQL private DNS zone or delegated-subnet private DNS zone
   275	   - Container Apps private endpoint DNS zone if using Container Apps private endpoints
   276	7. Disable public network access on PaaS resources after private paths are verified.
   277	8. Replace shared keys with managed identity/RBAC wherever the SDK and service support it.
   278	
   279	## Suggested implementation backlog
   280	
   281	### Phase 1: immediate security controls
   282	
   283	- Keep production validation for weak JWT secret, wildcard CORS, disabled Twilio validation, and test org header override.
   284	- Add missing production secrets and environment variables to Container Apps:
   285	  - `JWT_SECRET_KEY`
   286	  - `TWILIO_VALIDATE_WEBHOOKS=true`
   287	  - Twilio account/API credentials from Key Vault
   288	- Remove or permanently disable production `X-Organization-Id` fallback.
   289	- Replace Service Bus root key with least-privilege credentials or managed identity.
   290	
   291	### Phase 2: private network foundation
   292	
   293	- Add VNet, subnets, private DNS zones, and private endpoints.
   294	- Convert API Container App to internal ingress.
   295	- Add WAF edge for the web tier.
   296	- Migrate PostgreSQL from public firewall rule to private networking.
   297	
   298	### Phase 3: enterprise hardening
   299	
   300	- Upgrade ACR to Premium and Service Bus to Premium for Private Link support.
   301	- Disable public network access on Key Vault, Redis, ACR, PostgreSQL, and Service Bus where supported.
   302	- Add Azure Monitor Private Link Scope if private-only telemetry is required.
   303	- Add Azure Policy assignments to deny public network access and require private endpoints for production PaaS.
   304	- Add automated deployment validation that fails if public endpoints remain enabled outside approved exceptions.
   305	
   306	## Concrete Bicep changes to plan
   307	
   308	The following are recommended as separate, reviewable infrastructure changes:
   309	
   310	1. Add `infra/modules/network.bicep` for VNet, subnets, NSGs, route tables, and private DNS links.
   311	2. Add private endpoint modules per service or a generic private endpoint module.
   312	3. Update `postgres.bicep` to remove `allowAzureServices` and use private networking.
   313	4. Update `keyVault.bicep` to disable public network access and configure private endpoint.
   314	5. Update `containerRegistry.bicep` to use Premium SKU in production and configure private endpoint.
   315	6. Update `serviceBus.bicep` to use Premium SKU in production, disable local/root shared keys where feasible, and configure private endpoint.
   316	7. Update `redis.bicep` to configure private endpoint and public access controls.
   317	8. Update `containerApps.bicep` to use VNet-integrated environment and internal API ingress.
   318	9. Add deployment outputs/checks that report every public endpoint and fail production deployments unless explicitly approved.
   319	
   320	## Final answer to the Private Link question
   321	
   322	Based on the current repository state, **Private Link is not enabled** for the deployed services, and the infrastructure does **not** guarantee all application data-plane traffic is private/backbone-only. The deployment is Azure-hosted and uses HTTPS/TLS and identity controls, but enterprise private connectivity requires explicit VNet, private endpoint, private DNS, internal ingress, and public-network-disablement configuration that is currently absent.
6c80e07 Add enterprise security analysis report