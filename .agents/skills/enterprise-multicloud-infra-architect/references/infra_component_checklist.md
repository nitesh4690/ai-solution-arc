# Multi-Cloud Infrastructure Component Checklist

Use this file in Steps 2–4 of the skill. Every domain in §2 must end up "Designed" or "N/A (reason)".

---

## 1. Multi-Cloud Strategy Patterns

| Pattern | Use when | Network implication | Data implication | Main risk |
|---|---|---|---|---|
| Workload-partitioned | Different workloads have best-fit clouds (e.g. AI on GCP, ERP on Azure) | Moderate inter-cloud traffic; private backbone for shared services | Each workload owns its data; integration via APIs/events | Hidden egress cost on integrations |
| Active/Passive DR | Regulator or board requires cloud-provider failure tolerance | Standby cloud must be pre-wired (connectivity, DNS, IAM) | Async replication; RPO = replication lag | DR drift — standby never tested |
| Active/Active | Global users + very high availability + cloud-neutral platform | Global LB/GSLB across clouds, low-latency backbone | Multi-writer or partitioned data (CRDTs, conflict resolution) | Complexity, consistency, cost ×2 |
| Hybrid extension / burst | Large on-prem estate, data gravity on-prem | High-bandwidth private circuits are critical path | Data stays on-prem or replicated selectively | Circuit is single point of failure |

### Backbone pattern options
| Option | Pros | Cons |
|---|---|---|
| On-prem / colo transit hub (all clouds land in colo, routed by enterprise routers/firewalls) | Full control, single inspection point, reuses existing circuits | Hairpinning latency, colo hardware ops |
| Cloud exchange fabric (Equinix Fabric, Megaport, Console Connect) with virtual routers | Fast to provision, cloud-to-cloud without on-prem hop | Extra vendor, per-port cost |
| Cloud-native WAN (AWS Cloud WAN, Azure Virtual WAN, GCP Network Connectivity Center) | Managed, policy-based segments | Each is single-cloud; still need cross-cloud links |
| Multi-cloud network overlay (Aviatrix, Alkira, Prosimo) | Uniform control plane, segmentation & visibility across clouds | Licensing, overlay dependency |
| Cross-Cloud Interconnect / Azure–OCI style direct interconnects | Lowest latency between specific pairs | Only for supported pairs/locations |

---

## 2. The 12 Critical Infrastructure Domains

For each item: **Component per cloud | SKU/tier | HA posture | Rationale**.

### D1. Landing Zone & Resource Hierarchy
- [ ] Org root / tenant / organization structure (AWS Organizations + Control Tower, Azure Management Groups + ALZ, GCP Organization + Folders)
- [ ] Account/subscription/project vending per environment (prod / non-prod / sandbox) and per workload
- [ ] Shared-services accounts: network hub, security/log archive, identity, shared tooling
- [ ] Guardrails: SCPs / Azure Policy / Org Policy constraints (region restriction, deny public IPs, enforce encryption)
- [ ] Naming & tagging standard (owner, cost-center, env, data-classification)

### D2. Network Topology & IP Plan
- [ ] Hub (transit/inspection) VPC/VNet per region per cloud
- [ ] Spoke VPCs/VNets per workload/env; attachment via TGW / VNet peering or vWAN hub / NCC or Shared VPC
- [ ] Subnet tiers per AZ: public/DMZ, private-app, data, management, firewall/transit, (GPU) node subnets, private-endpoint subnets
- [ ] Non-overlapping CIDR plan incl. on-prem; secondary ranges for K8s pods/services
- [ ] Route domains / segments (prod, non-prod, shared, PCI) and route-table design
- [ ] IPv6 decision

### D3. Hybrid & Inter-Cloud Connectivity
- [ ] Primary private circuits: AWS Direct Connect, Azure ExpressRoute, GCP Dedicated/Partner Interconnect (bandwidth, location, redundancy model — 2 circuits in 2 locations for 99.99%)
- [ ] Backup: site-to-site IPsec VPN (AWS S2S VPN, Azure VPN Gateway, GCP HA VPN)
- [ ] BGP design: ASN plan, route summarisation, AS-path prepending for primary/backup, max-prefix limits
- [ ] Cloud-to-cloud path (see backbone options) and encryption in transit (MACsec / IPsec over circuit)
- [ ] Branch/user connectivity: SD-WAN, SASE/ZTNA

### D4. DNS & Service Discovery
- [ ] Private zones per cloud (Route 53 private hosted zones, Azure Private DNS, Cloud DNS private zones)
- [ ] Hybrid resolution: Route 53 Resolver in/outbound endpoints, Azure DNS Private Resolver, Cloud DNS forwarding/peering zones; on-prem conditional forwarders
- [ ] Single authoritative owner per namespace (avoid split-brain)
- [ ] Public DNS + global traffic management / GSLB (Route 53 health-checked routing, Azure Traffic Manager / Front Door, Cloud DNS routing policies, or NS1/Akamai for cross-cloud)
- [ ] Private endpoint DNS integration (privatelink zones)

### D5. Edge, Ingress & Egress
- [ ] CDN (CloudFront, Azure Front Door, Cloud CDN, or Akamai/Cloudflare cross-cloud)
- [ ] WAF + bot management; DDoS protection (Shield Advanced, Azure DDoS Protection, Cloud Armor)
- [ ] API gateway (API Gateway, APIM, Apigee) and L7 load balancers (ALB, App Gateway, Global External ALB)
- [ ] L4/internal LBs (NLB, Azure Load Balancer, Internal TCP/UDP LB)
- [ ] Egress: NAT gateways, centralised egress firewall / proxy with FQDN filtering
- [ ] Ingress inspection path (internet → WAF → NGFW → app) documented

### D6. Network Security & Segmentation
- [ ] Hub NGFW (AWS Network Firewall / Gateway LB + Palo Alto/Fortinet; Azure Firewall Premium; Cloud NGFW)
- [ ] Security groups / NSGs / VPC firewall rules, hierarchical firewall policies
- [ ] Micro-segmentation in K8s (network policies, service mesh mTLS)
- [ ] Private connectivity to PaaS (PrivateLink, Private Endpoint, Private Service Connect); no public PaaS endpoints
- [ ] Zero-trust admin access (SSM Session Manager / Azure Bastion / IAP), no public SSH/RDP
- [ ] IDS/IPS, flow logs, traffic mirroring where required

### D7. Identity & Access
- [ ] Workforce IdP (Entra ID / Okta) federated into all clouds (IAM Identity Center, Entra, Workforce Identity Federation)
- [ ] Workload identity (IRSA / EKS Pod Identity, Azure Workload Identity, GKE Workload Identity); cross-cloud workload identity federation (no long-lived keys)
- [ ] PAM & break-glass accounts; JIT elevation (PIM)
- [ ] Secrets & keys: KMS / Key Vault / Cloud KMS, HSM where required, external key manager (BYOK/HYOK)
- [ ] Certificate management (ACM / Key Vault certs / Certificate Manager, internal PKI)

### D8. Compute & Platform
- [ ] Kubernetes: EKS / AKS / GKE — cluster per env/region, private API endpoint, node pools (system, general, GPU, spot)
- [ ] Multi-cluster management (Rancher, Anthos/GKE Enterprise, Azure Arc, Argo CD fleet)
- [ ] Service mesh (Istio / Linkerd / Cilium) incl. cross-cluster/cross-cloud east-west gateways
- [ ] Container registry with replication (ECR, ACR geo-replication, Artifact Registry) + image signing
- [ ] VMs / scale sets for non-containerised workloads; serverless (Lambda, Functions, Cloud Run)
- [ ] GPU/accelerator capacity strategy (reservations, quotas per region)

### D9. Data & Storage
- [ ] Relational (RDS/Aurora, Azure SQL/PostgreSQL Flexible, Cloud SQL/AlloyDB/Spanner)
- [ ] NoSQL/cache (DynamoDB, Cosmos DB, Firestore/Bigtable, ElastiCache/Azure Cache/Memorystore)
- [ ] Object storage (S3, Blob/ADLS Gen2, GCS) with versioning, lifecycle, object lock where needed
- [ ] Streaming (MSK/Kinesis, Event Hubs, Pub/Sub, Confluent cross-cloud)
- [ ] Cross-region / cross-cloud replication topology and data residency boundaries
- [ ] Backup vaults (AWS Backup, Azure Backup/Recovery Services, Backup and DR Service) incl. immutable/air-gapped copy

### D10. Resilience, HA & DR
- [ ] Every tier-1 component ≥2 AZs; stateful tier replicated
- [ ] Region pairing and cross-cloud DR target per workload tier (tier-1/2/3 mapping)
- [ ] RPO/RTO per data store and the mechanism that achieves it
- [ ] Failover orchestration: DNS/GSLB failover, IaC re-hydration, runbooks, DR drills cadence
- [ ] Dependency map incl. shared services (IdP, DNS, CI/CD) — DR for the DR tooling
- [ ] Single-point-of-failure register

### D11. Observability & Operations
- [ ] Central log archive (immutable) and SIEM (Sentinel, Chronicle/SecOps, Splunk) ingesting all clouds
- [ ] Metrics & tracing (Prometheus/Grafana, Datadog, OpenTelemetry collectors per cluster)
- [ ] Network telemetry: VPC/NSG flow logs, TGW/vWAN logs, DNS query logs
- [ ] CSPM / CNAPP (Security Hub, Defender for Cloud, Security Command Center, Wiz/Prisma)
- [ ] Alerting → on-call → ITSM integration; SLOs per tier

### D12. Governance, Cost & Automation
- [ ] IaC (Terraform/OpenTofu modules per cloud, remote state per account), GitOps for clusters
- [ ] Policy-as-code (OPA/Conftest, Sentinel, Checkov/tfsec) in pipeline
- [ ] FinOps: budgets, anomaly alerts, commitment strategy (Savings Plans, Reservations, CUDs), egress cost model
- [ ] Tag enforcement and showback/chargeback
- [ ] Change management & drift detection

---

## 3. Cross-Cloud Equivalence Map

| Capability | AWS | Azure | GCP | On-prem / neutral |
|---|---|---|---|---|
| Org hierarchy | Organizations, OUs, Control Tower | Mgmt Groups, Subscriptions, ALZ | Organization, Folders, Projects | — |
| Network | VPC | VNet | VPC (global), Shared VPC | VLAN/VRF |
| Hub/transit | Transit Gateway, Cloud WAN | Hub VNet, Virtual WAN | NCC, Shared VPC host | Core routers |
| Private circuit | Direct Connect (+ DX Gateway) | ExpressRoute (+ Global Reach) | Dedicated / Partner Interconnect | MPLS, colo cross-connect |
| VPN | Site-to-Site VPN | VPN Gateway | HA VPN + Cloud Router | IPsec firewall |
| Private PaaS access | PrivateLink / VPC endpoints | Private Endpoint / Private Link | Private Service Connect | — |
| Firewall | Network Firewall, GWLB + NVA | Azure Firewall (Premium) | Cloud NGFW | Palo Alto / Fortinet |
| WAF / DDoS | AWS WAF, Shield Adv. | WAF on Front Door/App GW, DDoS Protection | Cloud Armor | F5, Akamai, Cloudflare |
| Global LB / CDN | CloudFront, Global Accelerator, Route 53 | Front Door, Traffic Manager | Global External ALB, Cloud CDN | Akamai, Cloudflare, NS1 |
| L7 LB | ALB | Application Gateway | External/Internal ALB | F5 / NGINX |
| DNS hybrid | Route 53 Resolver endpoints | DNS Private Resolver | Cloud DNS forwarding/peering | Infoblox, BIND |
| Kubernetes | EKS | AKS | GKE | OpenShift, Rancher |
| Registry | ECR | ACR | Artifact Registry | Harbor |
| Keys | KMS, CloudHSM | Key Vault, Managed HSM | Cloud KMS, Cloud HSM, EKM | Thales, HashiCorp Vault |
| Identity | IAM Identity Center | Entra ID, PIM | Cloud Identity, Workforce IdF | AD, Okta |
| Admin access | SSM Session Manager | Azure Bastion | IAP TCP forwarding | Jump host / PAM |
| Object storage | S3 | Blob / ADLS Gen2 | Cloud Storage | MinIO, NetApp |
| Backup | AWS Backup | Azure Backup | Backup and DR | Veeam, Commvault |
| Logs / SIEM | CloudWatch, Security Lake | Monitor, Sentinel | Cloud Logging, SecOps | Splunk, Elastic |
| CSPM | Security Hub, GuardDuty | Defender for Cloud | Security Command Center | Wiz, Prisma |

---

## 4. IP Address Plan Recipe

Default supernet: `10.0.0.0/8` for cloud, on-prem keeps its existing ranges (commonly `172.16.0.0/12` or parts of `10.x` — **check and exclude**).

| Level | Allocation | Example |
|---|---|---|
| Cloud | /10 each | AWS `10.0.0.0/10`, Azure `10.64.0.0/10`, GCP `10.128.0.0/10`, reserve `10.192.0.0/10` |
| Region | /14 per region | AWS us-east-1 `10.0.0.0/14`, eu-west-1 `10.4.0.0/14` |
| Hub VPC/VNet | /22 | `10.0.0.0/22` |
| Spoke VPC/VNet | /20 (prod), /21 (non-prod) | `10.0.16.0/20` |
| Subnet per tier per AZ | /24 app, /25 data, /26 mgmt, /27–/28 firewall/GW | `10.0.16.0/24` app-az1 |
| K8s pods/services | Secondary/non-routable range (`100.64.0.0/10` CGNAT space) or overlay CNI | — |

Rules: summarise per cloud/region at BGP edges; never re-use a CIDR across environments that may ever be connected; keep ≥50% of each block unallocated.

## 5. Connectivity Matrix Template

| # | Source zone | Destination zone | Path | Ports/protocol class | Encryption | Inspection | Allowed |
|---|---|---|---|---|---|---|---|
| C1 | Internet users | AWS prod web | CDN → WAF → ALB → EKS ingress | 443/HTTPS | TLS 1.2+ | WAF + NGFW | Yes |
| C2 | AWS prod spoke | Azure DR spoke | TGW → DX → colo router → ER → vWAN hub | App-specific | MACsec/IPsec | Hub NGFW both sides | Yes |
| C3 | Non-prod spoke | Prod spoke | — | any | — | — | **Deny** |
