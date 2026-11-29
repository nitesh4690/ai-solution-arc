# IDP for Insurance Claims — Multi-Cloud Infrastructure Architecture

| Field | Value |
|---|---|
| Version | 1.0 |
| Date | 2026-11-15 |
| Author | Enterprise Architecture |
| Status | Draft — for architecture review |
| Skill | [`enterprise-multicloud-infra-architect`](../../../.agents/skills/enterprise-multicloud-infra-architect/SKILL.md) |
| Diagram | [`multicloud-infrastructure.drawio`](multicloud-infrastructure.drawio) (8 pages, passes `infra_drawio.py validate`: 0 errors / 0 warnings) |
| Upstream inputs | [`Session2_IDP_Problem_Statement.pdf`](../Session2_IDP_Problem_Statement.pdf) · [`algorithm-recommendation.md`](../algorithm-recommendation.md) · [`system-design.md`](../system-design.md) · [`idp-insurance-architecture.drawio`](../idp-insurance-architecture.drawio) |

## 1. Executive Summary

The IDP platform runs **active in AWS us-east-1** with a **warm-standby copy in us-west-2**. **Azure (East US 2)** has two narrow jobs: (a) a *degraded-mode AI tier* — Document Intelligence and Azure OpenAI — that takes over when self-hosted GPU serving is unavailable, and (b) a *third, immutable copy* of regulated documents and audit records held outside AWS. GCP is out of scope; its address space is reserved.

All three estates (AWS, Azure, on-prem claims DC) connect privately through a **pair of Equinix Fabric Cloud Routers in two metros** (Ashburn, New York). Each cloud attaches to them with redundant circuits (hosted Direct Connect, ExpressRoute, Metro Ethernet), and IPsec VPNs serve as last-resort backup. Each cloud uses a hub-and-spoke network: AWS Transit Gateway with a central inspection VPC, and Azure vWAN with a secured hub. No workload VPC can reach the internet directly. The AI fallback traffic to Azure only ever carries PII-masked payloads over the private path.

Top risks: GPU capacity in the DR region, how the Azure OpenAI fallback is handled for data protection, and the operational maturity of a two-cloud network. Mitigations are in §17.

## 2. Requirements, Assumptions & Constraints

### 2.1 Non-functional requirements

| ID | Requirement | Target | Source |
|---|---|---|---|
| NFR-01 | API availability | 99.9 % | system-design §12 |
| NFR-02 | Real-time latency (p95, end-to-end) | < 3 s | system-design §4 |
| NFR-03 | Batch throughput | > 1,000 docs/h; 10× burst | system-design §4 |
| NFR-04 | RPO / RTO (region loss) | ≤ 1 h / ≤ 4 h baseline → **this design targets ≤ 15 min / ≤ 2 h** (≤ 30 min degraded) | system-design §12, improved here |
| NFR-05 | Compliance | PII masked before any LLM; immutable audit trail; 7-year document retention | problem statement, system-design §5 L6 |
| NFR-06 | Data residency | United States only | assumption A3 |

### 2.2 Assumptions & Constraints

| # | Assumption / constraint | Impact if wrong |
|---|---|---|
| A1 | AWS stays primary, as set by the system design; Azure is used only for managed AI fallback + backup | A bigger Azure role needs Azure compute and its own landing-zone build-out (reserved 10.65.2.0/23) |
| A2 | On-prem uses `172.16.0.0/12` and nothing in `10.0.0.0/8` that conflicts with this plan | IP plan must be re-carved; check against IPAM before build |
| A3 | All regulated data stays in US regions (us-east-1, us-west-2, East US 2, Central US) | Region choice changes; Azure OpenAI model availability must be re-checked |
| A4 | Enterprise already has Entra ID (M365) synced from AD | Otherwise Keycloak/Identity Center federate to AD FS or Okta |
| A5 | The insurer has (or will contract) Equinix presence in Ashburn and New York | Use another exchange (Megaport) or land DX/ER directly in the on-prem DC; topology is unchanged |
| A6 | Volumes: thousands of claims/day, 0.5–2 M docs/yr, ~2 MB/doc average | 1 Gbps circuits suffice with 10× headroom; re-size if image-heavy |
| A7 | The existing `10.0.0.0/16` workload VPC CIDR and subnets from system-design §9 must be kept | Re-IP would simplify the plan but break existing Terraform |

## 3. Multi-Cloud Strategy

- **Pattern chosen:** *Workload-partitioned* with *in-cloud Active/Passive DR*. Core processing lives in AWS; Azure holds only the capabilities it does best for this use case (managed document AI, Azure OpenAI) plus an independent backup copy.
- **Why not cross-cloud Active/Active:** the pipeline depends on GPU-served LayoutLMv3/vLLM, Kafka, and a relational system of record. Running these in two clouds would double cost and add consistency problems (claims state, Kafka offsets) that 99.9 % availability does not justify.
- **Why Azure at all:** (1) the system design already chose Azure Document Intelligence and Azure OpenAI as fallbacks; (2) a copy of 7-year regulated records outside the primary provider protects against provider-level ransomware or account compromise.

| Cloud | Role | Regions | Workloads |
|---|---|---|---|
| AWS | Primary + DR | us-east-1 (active), us-west-2 (warm standby) | Ingestion, OCR, LayoutLMv3, vLLM, RAG, fraud scoring, data lake, Kafka, APIs |
| Azure | AI fallback + immutable 3rd copy | East US 2 (GRS secondary Central US) | Document Intelligence, Azure OpenAI (GPT-4o-mini), immutable Blob |
| GCP | — | — | Not used; `10.128.0.0/10` reserved |
| On-prem | System of record + users | Corporate DC + branches | Core claims system, AD/DNS, scan stations |

- **Backbone pattern:** *cloud exchange fabric* — two Equinix Fabric Cloud Routers in separate metros. Rejected alternatives:
  - *On-prem transit hub* — hairpins AWS⇄Azure traffic through the DC and makes DC hardware critical.
  - *Multi-cloud overlay* (Aviatrix/Alkira) — licence cost and a new control plane aren't justified for one AWS⇄Azure flow.
  - *Internet + IPsec only* — doesn't meet the "PII-masked but still private" posture; kept only as backup.

## 4. Landing Zone & Resource Hierarchy (D1)

**AWS Organizations + Control Tower**

| OU | Accounts |
|---|---|
| Security | `log-archive`, `audit` (Security Hub/GuardDuty delegated admin), `backup` (logically air-gapped vault) |
| Infrastructure | `network-hub` (TGWs, inspection VPCs, DX, R53 Resolver, PHZ), `shared-services` (ECR, Argo CD, interface endpoints) |
| Workloads/Prod | `idp-prod` (us-east-1 + us-west-2), `ml-train` (SageMaker) |
| Workloads/NonProd | `idp-dev`, `idp-stage` |

SCPs:
- Region allow-list: us-east-1, us-west-2 (+ global services).
- Deny creating IGW/NAT in Workloads OUs.
- Deny S3 public access changes.
- Deny disabling CloudTrail, Config or GuardDuty.
- Deny leaving the organization.
- Require IMDSv2.

**Azure Management Groups (ALZ):**
- `Platform/Connectivity` subscription: vWAN, Private DNS zones, DNS Private Resolver.
- `Platform/Management` subscription: Log Analytics, Defender.
- `LandingZones/Corp`: `sub-idp-ai-fallback-prod` and `sub-idp-backup`.

Azure Policies:
- Allowed locations: East US 2, Central US.
- Deny public network access on Cognitive Services, Storage and Key Vault.
- Require CMK on the backup storage account.
- Deploy diagnostic settings to Log Analytics.

**Tagging (enforced in both clouds):** `app=idp`, `env`, `owner`, `cost-center`, `data-class` (`pii`, `confidential`, `internal`), `dr-tier`.

## 5. Network Topology & IP Plan (D2)

Hub-and-spoke in each cloud (diagram page 02):
- **AWS:** one Transit Gateway per region with an **inspection hub VPC** (AWS Network Firewall in appliance mode, centralised NAT) and a **shared-services VPC** (Route 53 Resolver endpoints, centralised interface endpoints).
- **Azure:** a **vWAN secured hub** (Azure Firewall Premium with routing intent) and one spoke VNet.

**Changes to the existing VPC** (system-design §9):
1. Add a 3rd AZ (MSK needs 3 brokers across 3 AZs; tier-1 needs ≥ 2 AZs with headroom).
2. Remove NAT gateways and the IGW route from the spoke; egress is centralised.
3. Add dedicated `/22` EKS node subnets and run pods on a non-routable secondary CIDR (`100.64.0.0/16`, VPC CNI custom networking) so the routable space isn't used up.
4. Add `/28` TGW attachment subnets.

**TGW route domains:**

| Route table | Spokes | Routes |
|---|---|---|
| `rt-prod` | prod | 0/0 → inspection; ↔ shared; ↔ DXGW (on-prem, Azure); ↔ usw2 peering |
| `rt-nonprod` | dev/stage | 0/0 → inspection; ↔ shared; **no** route to prod or Azure |
| `rt-inspection` | hub | → all spokes |

| Cloud | Region | VPC/VNet | CIDR | Subnet | Tier | AZ | Subnet CIDR |
|---|---|---|---|---|---|---|---|
| AWS | us-east-1 | idp-prod | 10.0.0.0/16 | public | public (ALB only) | a / b / c | 10.0.1.0/24 · 10.0.2.0/24 · 10.0.3.0/24 |
| | | | | private-svc | private-app (MSK, MWAA, endpoints) | a / b / c | 10.0.10.0/24 · 10.0.11.0/24 · 10.0.12.0/24 |
| | | | | eks-nodes | private-app | a / b / c | 10.0.32.0/22 · 10.0.36.0/22 · 10.0.40.0/22 |
| | | | | data | data (RDS, ElastiCache) | a / b / c | 10.0.20.0/24 · 10.0.21.0/24 · 10.0.22.0/24 |
| | | | | tgw-attach | transit | a / b / c | 10.0.250.0/28 · .16/28 · .32/28 |
| | | | (secondary) | pods | non-routable | a / b / c | 100.64.0.0/18 · 100.64.64.0/18 · 100.64.128.0/18 |
| AWS | us-east-1 | inspection-hub | 10.1.0.0/22 | tgw-attach | transit | a / b / c | 10.1.0.0/28 · 10.1.0.16/28 · 10.1.0.32/28 |
| | | | | firewall | firewall | a / b / c | 10.1.1.0/26 · 10.1.1.64/26 · 10.1.1.128/26 |
| | | | | public-egress | public (NAT) | a / b / c | 10.1.2.0/26 · 10.1.2.64/26 · 10.1.2.128/26 |
| AWS | us-east-1 | shared-services | 10.1.4.0/22 | resolver-ep | mgmt | a / b | 10.1.4.0/26 · 10.1.4.64/26 |
| | | | | shared-endpoints | mgmt | a–c | 10.1.5.0/24 |
| | | | | tgw-attach | transit | a–c | 10.1.7.240/28 |
| AWS | us-east-1 | idp-nonprod | 10.2.0.0/16 | mirrors prod layout in 10.2.x | — | a / b | — |
| AWS | us-west-2 | idp-dr | 10.4.0.0/16 | mirrors prod layout in 10.4.x | — | a / b / c | e.g. 10.4.32.0/22 eks-nodes-a |
| AWS | us-west-2 | inspection-hub | 10.5.0.0/22 | mirrors use1 hub in 10.5.0–2.x | — | a / b / c | — |
| Azure | East US 2 | vWAN hub | 10.64.0.0/23 | (managed) | firewall/transit | zone-redundant | — |
| Azure | East US 2 | vnet-idp-ai-fallback | 10.65.0.0/22 | snet-private-endpoints | private-app | — | 10.65.0.0/24 |
| | | | | snet-dnspr-inbound / outbound | mgmt (delegated) | — | 10.65.1.0/28 · 10.65.1.16/28 |
| | | | | reserved | growth | — | 10.65.2.0/23 |

**Supernets:**
- On-prem: `172.16.0.0/12` (excluded).
- AWS: `10.0.0.0/10` (us-east-1 `10.0.0.0/14`, us-west-2 `10.4.0.0/14`).
- Azure: `10.64.0.0/10` (East US 2 `10.64.0.0/14`).
- GCP (reserved): `10.128.0.0/10`.
- Future: `10.192.0.0/10`.

**Overlap check:** none found. `infra_drawio.py validate` checks every VPC/subnet CIDR drawn on each page and reports 0 errors. Under 7 % of each region `/14` is allocated, which leaves ≥ 50 % growth headroom.

## 6. Hybrid & Inter-Cloud Connectivity (D3)

| Link | Type | Bandwidth | Locations | BGP ASN (local/peer) | Encryption | Backup path | SLA basis |
|---|---|---|---|---|---|---|---|
| DX-A / DX-B | Hosted Direct Connect, transit VIF → DX Gateway → TGW use1 + usw2 | 1 Gbps each | Equinix Ashburn / New York | 64600 (DXGW) / 65020, 65021 (FCR) | TLS 1.3 app-layer; IPsec-over-DX optional (ADR-05) | AWS⇄Azure IPsec VPN; on-prem S2S VPN | 2 connections, 2 locations (AWS "high resiliency" model) |
| ER | ExpressRoute Standard, private peering → vWAN hub ER gateway | 1 Gbps | Washington DC (primary link) / New York (secondary link) | 12076 (MS) · 65515 (vWAN) / 65020, 65021 | TLS 1.3 app-layer | AWS⇄Azure IPsec VPN | ER dual-link circuit across 2 peering locations |
| Metro-A / Metro-B | Metro Ethernet DC ⇄ FCR | 1 Gbps each | DC ⇄ Ashburn / New York | 65010 / 65020, 65021 | TLS 1.3 app-layer; MACsec if carrier supports | S2S VPN on-prem ⇄ TGW use1 | 2 diverse carriers |
| VPN-AZ | Site-to-site IPsec, TGW ⇄ vWAN VPN GW | ~1.25 Gbps/tunnel | Internet | 64512 / 65515 | IKEv2 AES-256-GCM | — (last resort) | AS-path prepend ×3 |
| VPN-OP | Site-to-site IPsec, DC NGFW ⇄ TGW | ~1.25 Gbps/tunnel | Internet | 65010 / 64512 | IKEv2 AES-256-GCM | — | AS-path prepend ×3 |

**BGP policy:**
- Summaries only; no default route; no internet transit.
- Local-pref 200 via FCR-A, 100 via FCR-B.
- BFD 300 ms × 3; max-prefix 100.
- Non-prod `10.2.0.0/16` filtered towards Azure and on-prem.

**Connectivity matrix:**

| # | Source | Destination | Path | Ports | Encryption | Inspection | Allowed |
|---|---|---|---|---|---|---|---|
| C1 | Internet claimants | idp-api (prod) | R53 → CloudFront/WAF → public ALB → Istio → Kong | 443 | TLS 1.3 | WAF, Shield | Yes |
| C2 | Partners | idp-api | Partner ALB (mTLS) + WAF → Istio → Kong | 443 | mTLS | WAF | Yes |
| C3 | Adjusters / scan stations (corp) | Internal ALB | DC → Metro-E → FCR → DX → TGW → prod | 443 | TLS 1.3 | DC NGFW | Yes |
| C4 | Claims adapter (prod) | Core Claims System (on-prem) | TGW → DX → FCR → Metro-E → DC NGFW | 443 (REST) / gRPC | mTLS | DC NGFW | Yes |
| C5 | Presidio-masked fallback clients (prod) | Azure OpenAI / DocAI PEs | TGW → DX → FCR → ER → vWAN hub (Azure FW) → PE | 443 | TLS 1.3 + Entra token | Azure FW Premium | Yes (masked payloads only) |
| C6 | Backup job (prod) | Azure Blob PE | same as C5 | 443 | TLS 1.3 | Azure FW | Yes |
| C7 | prod pods | Internet allow-list | TGW → inspection VPC NFW → NAT → IGW | 443 | TLS | NFW FQDN/SNI | Allow-list only |
| C8 | prod ⇄ DR | usw2 spoke | TGW inter-region peering | DB / Kafka / S3 replication | TLS | — | Yes |
| C9 | non-prod | prod / Azure / on-prem | — | any | — | — | **Deny** (route-table isolation) |
| C10 | Any spoke | Internet direct | — | any | — | — | **Deny** (no IGW/NAT in spokes, SCP) |

## 7. DNS & Service Discovery (D4)

| Zone | Authority | Type |
|---|---|---|
| `corp.example.com` | AD DNS (on-prem) | private |
| `aws.idp.internal` | Route 53 private hosted zone (network-hub account), associated with prod, nonprod, shared and DR VPCs | private |
| `privatelink.openai.azure.com`, `privatelink.cognitiveservices.azure.com`, `privatelink.blob.core.windows.net`, `privatelink.vaultcore.azure.net` | Azure Private DNS (connectivity subscription) | private |
| `idp.example.com`, `partners.idp.example.com` | Route 53 public, failover records with health checks | public |

**Forwarding (diagram page 03):**
- On-prem → AWS: AD conditional forwarder → R53 inbound endpoint.
- AWS → on-prem and AWS → Azure: R53 outbound rules, shared through RAM. Azure-bound queries go to the Azure DNS Private Resolver inbound endpoint (10.65.1.4).
- Azure → on-prem/AWS: Private Resolver outbound ruleset.
- Route 53 Resolver DNS Firewall applies on all VPCs; query logs go to the log archive.
- Resolver endpoints run in 2 AZs and are duplicated in us-west-2.

## 8. Edge, Ingress & Egress (D5)

**Ingress paths (diagram page 04):**

| Path | Route |
|---|---|
| Public | Route 53 → CloudFront (TLS 1.3) + AWS WAF (core, SQLi, bot control, rate limits) + Shield Advanced → public ALB (SG allows the CloudFront prefix list only, plus a secret-header origin lock) → Istio ingress → Kong (OAuth2/JWT, per-client limits, 25 MB request cap) |
| Partners | Dedicated **partner ALB with mTLS verify mode** and per-partner CA trust store, plus regional WAF |
| Email | Amazon SES inbound receipt rules (spam/virus scan) → S3 Bronze → SNS → Kafka bridge |
| Corporate users | Internal ALB reached only over the private circuits |

**Egress:**
- Spokes have no NAT or IGW.
- Traffic goes TGW → inspection VPC → Network Firewall (TLS SNI/FQDN allow-list, Suricata IPS, drop-established default) → NAT → IGW.
- AWS APIs are reached only through gateway and interface endpoints.
- Model weights are never pulled from public hubs at runtime: CI mirrors them into S3/ECR.

## 9. Network Security & Segmentation (D6)

Trust zones (diagram page 05), each with an enforcement point on its boundary:

| Zone | Contents | Boundary control |
|---|---|---|
| Z0 Internet | Users, senders | → WAF |
| Z1 Edge/DMZ | CloudFront, ALBs, SES (no customer compute) | → ALB SG → pod SG |
| Z2 Application | EKS | → SG + NACL |
| Z3 Data | RDS, S3, MSK, DynamoDB | — |
| Z4 External AI | Azure | AWS NFW + Azure Firewall |

Inside Z2:
- K8s NetworkPolicy default-deny.
- Istio mTLS STRICT.
- Security Groups for Pods to reach RDS.
- Kyverno admits signed images only and enforces Pod Security "restricted".

**Presidio PII masking is a required network hop**: the only workload identity allowed to call Azure is the masking service's egress client (enforced by Istio AuthorizationPolicy plus an NFW rule).

**Admin access:** SSM Session Manager and the EKS private endpoint only. No bastions; no SSH/RDP security groups.

## 10. Identity & Access (D7)

| Need | Design |
|---|---|
| Workforce | Entra ID (synced from AD, MFA + Conditional Access, PIM) → IAM Identity Center (SAML/SCIM, permission sets `PlatformAdmin`, `MLEng`, `ReadOnly`, `SecAudit`) · Azure RBAC native |
| App users | Keycloak HA ×3 on EKS (RDS backend): adjusters via OIDC broker to Entra; partners via client-credentials bound to an mTLS certificate. Claimants via Amazon Cognito |
| Workloads (AWS) | EKS Pod Identity → least-privilege IAM roles |
| Workloads (AWS → Azure) | **Entra workload identity federation** trusting the EKS OIDC issuer → `Cognitive Services User` role. Azure OpenAI/DocAI local keys **disabled** |
| CI/CD | GitHub Actions OIDC → plan/apply/push roles; no long-lived keys |
| Keys | KMS multi-Region CMKs per data class (doc-pii, records, audit, logs); Azure Key Vault Premium (HSM-backed) CMK for backup storage |
| Secrets & certs | Secrets Manager (30-day rotation) + External Secrets; AWS Private CA for partner mTLS and mesh roots; ACM public certs |
| Break-glass | 2 accounts per cloud, hardware MFA in safe, any use → P1 alert |

## 11. Compute & Platform (D8)

| Cloud | Cluster/Service | Region/AZs | Node pools / SKU | Scaling | Notes |
|---|---|---|---|---|---|
| AWS | EKS `idp-prod-use1` | use1 a/b/c | system m6i.xlarge ×3 | fixed | Private API endpoint; **move to a currently supported EKS version (1.29 is past support — verify current calendar)** |
| | | | general m6i.4xlarge | Karpenter 3–12 nodes; HPA/KEDA per deployment | Compute Savings Plan baseline |
| | | | gpu-triton g4dn.2xlarge (T4) | 2–6 | LayoutLMv3 ONNX fits T4 |
| | | | **gpu-llm g6.2xlarge (L4 24 GB)** | 2–4 | **Changed from g4dn**: Llama-3-8B fp16 ≈ 16 GB of weights, so it can't fit on a 16 GB T4 with KV cache. Alternative: AWQ-int4 on g4dn (accuracy test needed) |
| | | | gpu-batch-spot g4dn/g6 Spot | 0–N, scale-to-zero 02:00–06:00 | Batch reprocessing |
| AWS | EKS `idp-dr-usw2` | usw2 a/b/c | same pools at minimum; gpu-llm 0 with **ODCR ×2** | Argo CD `dr-active` overlay | Warm standby |
| AWS | MWAA | use1 | managed | — | **Replaces** the self-hosted `airflow-scheduler` (system design listed both) |
| AWS | SageMaker training | use1 (`ml-train` acct) | Spot | per job | VPC mode |
| AWS | ECR (shared-services) | use1 → usw2 replication | — | — | cosign signing, Inspector scans |
| Azure | Azure OpenAI GPT-4o-mini (Standard) · Document Intelligence S0 | East US 2 | managed | TPM/TPS quotas sized for 100 % of peak for 4 h | Model version pinned; **verify regional availability and retirement dates** |

## 12. Data & Storage (D9)

| Data store | Cloud/Region | Engine/tier | Classification | Replication | Backup | RPO | RTO |
|---|---|---|---|---|---|---|---|
| S3 Bronze (raw docs) | AWS use1 | S3, SSE-KMS, Object Lock compliance 7 y | PII | CRR + RTC → usw2; nightly → Azure Blob immutable | Versioning + AWS Backup | ≤ 15 min (usw2) / 24 h (Azure) | ≤ 2 h |
| S3 Silver / Gold | AWS use1 | S3 Intelligent-Tiering | PII / confidential | CRR + RTC → usw2 | Versioning | ≤ 15 min | ≤ 2 h |
| S3 models | AWS use1 | S3 | internal | CRR → usw2 | Versioning | ≤ 15 min | ≤ 30 min |
| RDS PostgreSQL (metadata, Gold records, audit, **pgvector KB**) | AWS use1 | db.r6g.xlarge Multi-AZ | PII | Cross-region read replica usw2 | AWS Backup daily + cross-region copy; PITR 35 d | seconds–min | ≤ 1 h (promote) |
| DynamoDB (extraction results) | AWS use1 | on-demand | confidential | Global table usw2 | PITR | ~1 s | minutes |
| MSK | AWS use1 | 3 brokers / 3 AZ, RF 3, min.insync 2 | PII in transit | MSK Replicator → usw2 | 7-day retention | ≤ 1 min | ≤ 30 min |
| ElastiCache Redis | AWS use1 | Multi-AZ | transient | none (rebuilt) | — | n/a | warm on failover |
| Azure Blob (immutable) | Azure East US 2 | Storage v2, time-based immutability 7 y, GRS → Central US, CMK | PII | GRS | — | 24 h | ≤ 4 h (restore source) |

**Vector store decision:** use **pgvector on RDS** instead of Pinecone (ADR-03). It keeps the policy KB inside the VPC and avoids SaaS egress and a separate data-residency review.

## 13. Resilience, HA & DR (D10)

**Tier mapping:**
- Tier 1: real-time API, extraction, validation.
- Tier 2: batch, fraud analytics.
- Tier 3: MLOps, retraining.

**Failover:**

| Event | Response | Target |
|---|---|---|
| AZ failure | Automatic | — |
| GPU or model-serving failure | Automatic switch to the Azure degraded-mode AI | ≤ 5 min |
| Region failure | **Human-approved runbook**: promote RDS replica → repoint consumers to the replicated MSK → Argo CD `dr-active` → Karpenter scales pools → Route 53 failover | ≤ 2 h full; ≤ 30 min degraded via Azure AI |

AWS FIS game-days run quarterly; results are recorded in ServiceNow.

| SPOF | Impact | Mitigation | Residual risk |
|---|---|---|---|
| Equinix as single exchange provider | Loss of all private inter-cloud/hybrid paths | Two metros, IPsec VPN backups for AWS⇄Azure and on-prem⇄AWS | Lower bandwidth on VPN during dual-metro outage |
| GPU capacity in usw2 | DR cannot serve LayoutLMv3/vLLM | ODCR ×2 in usw2; Azure degraded mode | ODCR cost; DocAI accuracy differs from LayoutLMv3 |
| Keycloak | All app logins fail | 3 replicas across AZs, RDS Multi-AZ, DR copy | Realm config drift — export via GitOps |
| Kong | API ingress outage | 3–6 replicas, PDB, multi-AZ | — |
| Single EKS cluster per region | Cluster-wide misconfiguration | Blue/green cluster upgrades; Kyverno policies | Shared blast radius for all namespaces |
| Core Claims System (on-prem) | Validated claims can't be posted | Kafka buffers 7 days; adapter retries | Depends on DC DR (out of scope) |

## 14. Observability & Operations (D11)

**Sources** (diagram page 08):
- OTel traces (API → OCR → LayoutLMv3 → RAG → Kafka) and Prometheus metrics.
- AI/ML metrics: STP, F1, OCR confidence, drift, fallback ratio, DCGM.
- Network logs: VPC/TGW flow, NFW, Resolver queries, WAF/ALB/CloudFront, BGP state.
- Control-plane logs: CloudTrail, Config, GuardDuty, EKS audit.
- Azure diagnostics.
- Per-document audit events.

**Stack:**

| Purpose | Tool |
|---|---|
| Metrics | Amazon Managed Prometheus |
| Dashboards | Amazon Managed Grafana (SLO dashboards) |
| Logs + traces | Amazon OpenSearch (logs; Jaeger backend) |
| Archive | Log-archive S3 with Object Lock, 7 years |
| Security data lake | Amazon Security Lake (OCSF) |
| SIEM/SOAR | **Microsoft Sentinel**, covering both clouds plus Entra ID (ADR-06) |

**Alerting:**

| Alert | Threshold |
|---|---|
| STP rate | < 93 % |
| Latency | p95 > 4 s |
| BGP | Session down |
| Fallback ratio | > 10 % |
| Replication lag | > 15 min |
| GPU pods | Pending |

Alerts route PagerDuty → ServiceNow; Sentinel incidents go to the SOC.

## 15. Governance, Cost & Automation (D12)

- **IaC:** Terraform modules (`terraform/aws`, `terraform/azure`).
  - PR checks: fmt, validate, tflint, Checkov, OPA/Conftest (no public IPs, mandatory tags, CIDR-registry check).
  - Plan per account/subscription through read-only OIDC roles → CAB approval → apply from CI only.
  - State: S3 backend per account with native locking, KMS-encrypted; Azure state in a PE-only storage account.
  - Nightly drift detection raises a ServiceNow ticket. In-cluster config is managed by Argo CD.
- **Policy-as-code at three layers:** org (SCP / Azure Policy), pipeline (OPA / Checkov), cluster (Kyverno). Exceptions need an ADR and an expiry date.
- **FinOps:**
  - Cost data: CUR 2.0 + Azure cost exports in FOCUS format → one dashboard; tags enforced; budgets and anomaly detection in both clouds.
  - Commitments: Compute Savings Plan for the CPU baseline, GPU on-demand + ODCR, Spot for batch.
  - KPI: **cost per processed document**.
  - Inter-cloud egress (DX data-transfer-out plus ER) is tracked as its own line item. The main driver is fallback traffic, so a sustained fallback ratio above 10 % is both a reliability and a cost alert.

## 16. Architecture Decisions (ADRs)

| ADR | Decision | Options considered | Rationale | Consequences |
|---|---|---|---|---|
| ADR-01 | Workload-partitioned multi-cloud; DR inside AWS (us-west-2) | Cross-cloud active/passive; active/active | GPU + Kafka + RDS stack is expensive to duplicate across clouds; 99.9 % doesn't need it | AWS-wide outage → BCP manual mode (data preserved in Azure) |
| ADR-02 | Equinix Fabric Cloud Router pair as backbone | On-prem transit; Aviatrix overlay; internet IPsec | Private AWS⇄Azure path without DC hairpin; no new overlay control plane | New vendor contract; FCR must be verified for both metros |
| ADR-03 | pgvector on RDS instead of Pinecone | Pinecone (SaaS / PrivateLink), OpenSearch k-NN | Keeps policy KB in-VPC, reuses RDS HA/DR | Vector search scale is limited by RDS size; fine for a policy KB |
| ADR-04 | Centralised egress inspection; no NAT in spokes | Distributed NAT per VPC | Single allow-list control point for PII platform | TGW data-processing cost; hub becomes critical (3 AZ) |
| ADR-05 | TLS 1.3 / mTLS end-to-end over private circuits; no L3 encryption on 1G hosted circuits initially | IPsec over DX/ER; MACsec (needs dedicated 10G) | Payloads are masked and TLS-protected; IPsec-over-DX adds cost and throughput limits | Revisit if the regulator requires link-layer encryption |
| ADR-06 | Microsoft Sentinel as the cross-cloud SIEM | Splunk; Security Lake + OpenSearch | Entra ID + Azure already in the estate; native connectors for both clouds | Log-ingest cost — filter at source; keep raw logs in S3 archive |
| ADR-07 | g6 (L4) for vLLM; g4dn kept for Triton | g4dn + AWQ int4; g5 (A10G) | fp16 Llama-3-8B needs > 16 GB; L4 is more cost-efficient than A10G for 8B inference | Verify g6 quota and ODCR in both regions |
| ADR-08 | Azure workload identity federation for AWS→Azure calls | API keys in Secrets Manager | No static secrets crossing clouds; Entra conditional access + audit | Requires EKS OIDC issuer trust setup per cluster (prod + DR) |

## 17. Risks & Open Questions

| # | Risk / question | Likelihood | Impact | Owner | Mitigation / next step |
|---|---|---|---|---|---|
| R1 | Azure OpenAI data-handling (abuse monitoring, residency) not acceptable to Compliance even with masked payloads | M | H | CISO / Legal | Review DPA; apply for abuse-monitoring exemption; if refused, limit fallback to Document Intelligence and queue validation for human review |
| R2 | GPU capacity / quota for g6 in us-east-1 and us-west-2 | M | H | Platform | Raise quotas and ODCRs now; keep AWQ-on-g4dn as tested plan B |
| R3 | EKS version is out of support | H | M | Platform | Plan blue/green cluster upgrade before go-live |
| R4 | On-prem IP space conflicts with `10.0.0.0/8` plan | L | H | Network | Run IPAM export and confirm before Terraform |
| R5 | Equinix FCR / hosted DX / ER availability at chosen metros | L | M | Network | Confirm with provider; fall back to Megaport |
| R6 | DataSync support for Azure Blob as a destination | M | L | Platform | Verify; fall back to an AzCopy job on EKS |
| R7 | Team skills for operating two clouds' networking | M | M | EA / Ops | Runbooks, game-days, and keeping Azure scope narrow |
| Q1 | Does the regulator require cross-provider DR for full service, not just data? | — | — | Compliance | If yes, activate the reserved `10.65.2.0/23` and design Azure compute (ADR-01 revisit) |

## 18. Diagram Index

| Page | Name | What it shows |
|---|---|---|
| 1 | 01-Multi-Cloud-Overview | AWS (2 regions), Azure, on-prem, Equinix FCR backbone, circuits, VPN backups, replication and fallback paths |
| 2 | 02-Network-Topology-IP-Plan | Inspection hub, shared services and 3-AZ prod spoke with every subnet CIDR; DR and Azure VNets; TGW route domains; IP summary |
| 3 | 03-Hybrid-Interconnect-DNS | DC routers, FCR pair, DXGW/TGW, ExpressRoute/vWAN, BGP ASNs and policy, VPN backups, four DNS resolution flows, namespace ownership |
| 4 | 04-Edge-Ingress-Egress | Public, partner-mTLS, email and corporate ingress paths; inspected egress chain and allow-list; denied direct egress |
| 5 | 05-Security-Identity-Zones | Identity plane (Entra, Identity Center, Keycloak, Cognito, workload identity), zones Z0–Z4 with boundary controls, management zone, keys & secrets |
| 6 | 06-Compute-Platform | Prod EKS node pools and namespaces, GPU pools (L4 change), DR cluster, Azure managed AI capacity, shared platform services |
| 7 | 07-Data-Storage-DR | Every data store mirrored to DR with replication mechanism and RPO, Azure immutable copy, degraded-mode AI, RPO/RTO by scenario |
| 8 | 08-Observability-Governance | Telemetry sources → AMP/Grafana/OpenSearch/Security Lake/Sentinel → alerting/ITSM/SOC; landing zones, IaC pipeline, FinOps |

## Appendix A — Domain Checklist Result

| Domain | Status | Section | Notes |
|---|---|---|---|
| D1 Landing zone | Designed | §4 | Control Tower + ALZ |
| D2 Network & IP | Designed | §5 | 3-AZ re-layout of the existing VPC; overlap check clean |
| D3 Connectivity | Designed | §6 | Dual-metro FCR + VPN backups |
| D4 DNS | Designed | §7 | Single authority per namespace |
| D5 Edge | Designed | §8 | Partner mTLS on a separate ALB |
| D6 Net security | Designed | §9 | Presidio enforced as a network hop |
| D7 Identity | Designed | §10 | No static cross-cloud keys |
| D8 Compute | Designed | §11 | GPU SKU correction |
| D9 Data | Designed | §12 | pgvector replaces Pinecone |
| D10 HA/DR | Designed | §13 | RPO ≤ 15 min / RTO ≤ 2 h |
| D11 Observability | Designed | §14 | Sentinel cross-cloud |
| D12 Governance | Designed | §15 | Policy-as-code at 3 layers |

## Appendix B — Changes vs. upstream `system-design.md`

| # | Upstream statement | Change in this infra view | Why |
|---|---|---|---|
| 1 | VPC 10.0.0.0/16 with 2 AZs | 3 AZs; added eks-nodes /22, TGW-attach /28; pods on 100.64.0.0/16 | MSK 3-broker spread; IP headroom for EKS |
| 2 | NAT gateways in workload VPC | Centralised inspected egress | PII platform needs one egress control point |
| 3 | vLLM on g4dn.2xlarge (T4) | g6.2xlarge (L4 24 GB) | fp16 8B model doesn't fit in 16 GB with KV cache |
| 4 | EKS 1.29 | Current supported version | 1.29 is past its support window |
| 5 | Airflow as both MWAA and an EKS deployment | MWAA only | Remove duplicate |
| 6 | Pinecone / pgvector | pgvector | Data residency, in-VPC |
| 7 | Azure fallback reachability unspecified | Private path via DX → FCR → ER → private endpoints; workload identity | Avoid public internet for claims data |
| 8 | Region DR via snapshot restore (RPO 1 h / RTO 4 h) | Warm standby with live replicas (RPO ≤ 15 min / RTO ≤ 2 h) | Snapshot restore + GPU provisioning made 4 h at risk |

These changes should flow back into `system-design.md` §9–§10 and its Terraform once accepted.
