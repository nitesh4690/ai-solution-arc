# <System Name> — Multi-Cloud Infrastructure Architecture

| Field | Value |
|---|---|
| Version | 1.0 |
| Date | YYYY-MM-DD |
| Author | <Enterprise Architect> |
| Status | Draft / In Review / Approved |
| Diagram | `multicloud-infrastructure.drawio` (8 pages) |
| Upstream inputs | <problem statement, logical design, NFR doc> |

## 1. Executive Summary
3–6 sentences: clouds in scope and their roles, backbone pattern, availability/DR posture, top risks.

## 2. Requirements, Assumptions & Constraints
### 2.1 Non-functional requirements
| ID | Requirement | Target | Source |
|---|---|---|---|
| NFR-01 | Availability (tier-1) | 99.95% | |
| NFR-02 | RPO / RTO | 15 min / 1 h | |
| NFR-03 | Data residency | <regions> | |
| NFR-04 | Latency (p95 user → API) | <ms> | |

### 2.2 Assumptions & Constraints
| # | Assumption / constraint | Impact if wrong |
|---|---|---|

## 3. Multi-Cloud Strategy
- **Pattern chosen:** <Workload-partitioned / Active-Passive / Active-Active / Hybrid>
- **Role of each cloud:** | Cloud | Role | Regions | Workloads |
- **Backbone pattern:** <option> — rationale and rejected alternatives.

## 4. Landing Zone & Resource Hierarchy (D1)
Hierarchy per cloud, account/subscription/project list, guardrail policies, tagging standard.

## 5. Network Topology & IP Plan (D2)
Hub/spoke description, route domains/segments.

| Cloud | Region | VPC/VNet | CIDR | Subnet | Tier | AZ | Subnet CIDR |
|---|---|---|---|---|---|---|---|

Overlap check result: <none found / list>.

## 6. Hybrid & Inter-Cloud Connectivity (D3)
| Link | Type | Bandwidth | Locations | BGP ASN (local/peer) | Encryption | Backup path | SLA |
|---|---|---|---|---|---|---|---|

Connectivity matrix:

| # | Source | Destination | Path | Ports | Encryption | Inspection | Allowed |
|---|---|---|---|---|---|---|---|

## 7. DNS & Service Discovery (D4)
Namespace ownership, resolver endpoints, forwarding rules, GSLB policy.

## 8. Edge, Ingress & Egress (D5)
Ingress path, egress path, WAF/DDoS policies, API gateway.

## 9. Network Security & Segmentation (D6)
Trust zones, firewall placement, private endpoints, admin access model.

## 10. Identity & Access (D7)
Workforce federation, workload identity, PAM/break-glass, key & certificate management.

## 11. Compute & Platform (D8)
| Cloud | Cluster/Service | Region/AZs | Node pools / SKU | Scaling | Notes |
|---|---|---|---|---|---|

## 12. Data & Storage (D9)
| Data store | Cloud/Region | Engine/tier | Classification | Replication | Backup | RPO | RTO |
|---|---|---|---|---|---|---|---|

## 13. Resilience, HA & DR (D10)
Tier mapping, failover design and triggers, DR drill cadence, SPOF register.

| SPOF | Impact | Mitigation | Residual risk |
|---|---|---|---|

## 14. Observability & Operations (D11)
Telemetry sources → pipelines → tools; SLOs; alert routing.

## 15. Governance, Cost & Automation (D12)
IaC structure, policy-as-code, FinOps model (incl. inter-cloud egress estimate), drift detection.

## 16. Architecture Decisions (ADRs)
| ADR | Decision | Options considered | Rationale | Consequences |
|---|---|---|---|---|

## 17. Risks & Open Questions
| # | Risk / question | Likelihood | Impact | Owner | Mitigation / next step |
|---|---|---|---|---|---|

## 18. Diagram Index
| Page | Name | What it shows |
|---|---|---|
| 1 | 01-Multi-Cloud-Overview | |
| 2 | 02-Network-Topology-IP-Plan | |
| 3 | 03-Hybrid-Interconnect-DNS | |
| 4 | 04-Edge-Ingress-Egress | |
| 5 | 05-Security-Identity-Zones | |
| 6 | 06-Compute-Platform | |
| 7 | 07-Data-Storage-DR | |
| 8 | 08-Observability-Governance | |

## Appendix A — Domain Checklist Result
| Domain | Status (Designed / N/A) | Section | Notes |
|---|---|---|---|
| D1 Landing zone | | §4 | |
| D2 Network & IP | | §5 | |
| D3 Connectivity | | §6 | |
| D4 DNS | | §7 | |
| D5 Edge | | §8 | |
| D6 Net security | | §9 | |
| D7 Identity | | §10 | |
| D8 Compute | | §11 | |
| D9 Data | | §12 | |
| D10 HA/DR | | §13 | |
| D11 Observability | | §14 | |
| D12 Governance | | §15 | |
