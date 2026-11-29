# Draw.io MCP Workflow & Layout Spec for Multi-Cloud Infrastructure Diagrams

The drawio MCP server (`@drawio/mcp`, configured in root `mcp.json` / `.claude/mcp.json`) exposes:

| Tool | Use in this skill |
|---|---|
| `search_shapes` | Resolve exact stencil style strings for AWS/Azure/GCP/Cisco/K8s icons. **Always** use it for icons not listed in §5 — never guess `mxgraph.*` names. |
| `set_page` | Write one page's `<mxGraphModel>` XML into a local `.drawio` file (page must already exist → scaffold first). |
| `get_page` / `list_pages` | Read back / enumerate pages for edits and verification. |
| `open_drawio_xml` | Open the editor to preview a page. Use `routing: "libavoid"` for infra pages. Do **not** use `postLayout: "elk"` (it destroys containment layout). |
| `get_drawio_reference` (`format: "xml"`) | Only if you need layers, tags, metadata/placeholders or tables. |

If any call fails with a connection error, tell the user the drawio MCP server is disconnected (`/mcp` to reconnect) and fall back to `scripts/infra_drawio.py set-page`.

---

## 1. Tool Sequence

```
1. python <skill>/scripts/infra_drawio.py scaffold <out>.drawio [--title "<System>"]
2. mcp__drawio__list_pages(path=<out>.drawio)               # confirm 8 pages
3. for each page:
     a. search_shapes(...) for unresolved icons (batch related keywords; cache results)
     b. compose XML (rules in §2–§4)
     c. mcp__drawio__set_page(path, page="<page name>", content="<mxGraphModel ...>")
     d. mcp__drawio__open_drawio_xml(content=<same XML>, routing="libavoid")   # preview, optional per page but required for page 01
4. python <skill>/scripts/infra_drawio.py validate <out>.drawio   # fix every ERROR, review WARNs
```

Use absolute paths for `path` on Windows (e.g. `C:\\Users\\...\\multicloud-infrastructure.drawio`).

---

## 2. XML Rules (in addition to the MCP tool's built-in rules)

- Skeleton: `<mxGraphModel adaptiveColors="auto" pageWidth="2400" pageHeight="1500"><root><mxCell id="0"/><mxCell id="1" parent="0"/>…</root></mxGraphModel>`. No XML comments. `html=1` in every style. Escape HTML in `value`.
- **IDs**: prefix by page to keep them unique across the file: `p1-aws-cloud`, `p2-az-hub-vnet`, …
- **Containment**: every container has `container=1`; children use `parent="<container id>"` and coordinates **relative** to the container. An edge's `parent` is the innermost container holding both ends, otherwise `"1"`.
- **Tag for validation**: put a `infraType=<type>;` token in the style of each container/resource (ignored by draw.io, read by `validate`). Types: `cloud`, `onprem`, `region`, `vpc`, `az`, `subnet`, `circuit`, `firewall`, `dns`, `lb`, `k8s`, `db`, `storage`, `idp`, `kms`, `siem`, `legend`, `title`.
- Edges: `edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;` — no waypoints; let `libavoid` route.

---

## 3. Container Styles

| Level | Style |
|---|---|
| AWS cloud | `infraType=cloud;rounded=1;arcSize=2;container=1;collapsible=0;html=1;fillColor=none;strokeColor=#FF9900;strokeWidth=2;verticalAlign=top;align=left;spacingLeft=10;fontStyle=1;fontColor=#FF9900;` |
| Azure cloud | same with `strokeColor=#0078D4;fontColor=#0078D4;` |
| GCP cloud | same with `strokeColor=#4285F4;fontColor=#4285F4;` |
| On-prem / colo | same with `strokeColor=#5f6368;fontColor=#5f6368;dashed=1;` |
| Region | `infraType=region;rounded=1;arcSize=2;container=1;collapsible=0;html=1;fillColor=none;strokeColor=#147EBA;dashed=1;dashPattern=8 4;verticalAlign=top;align=left;spacingLeft=8;fontColor=#147EBA;` |
| VPC / VNet | `infraType=vpc;rounded=0;container=1;collapsible=0;html=1;fillColor=#F8FBF8;strokeColor=#248814;strokeWidth=1.5;verticalAlign=top;align=left;spacingLeft=8;fontColor=#248814;fontStyle=1;` (label: `name<br>CIDR`) |
| AZ | `infraType=az;rounded=0;container=1;collapsible=0;html=1;fillColor=none;strokeColor=#147EBA;dashed=1;verticalAlign=top;fontColor=#147EBA;fontSize=10;` |
| Subnet public/DMZ | `infraType=subnet;container=1;collapsible=0;html=1;fillColor=#E8F5E9;strokeColor=#7AA116;verticalAlign=top;align=left;spacingLeft=6;fontSize=10;` |
| Subnet private-app | same with `fillColor=#E3F2FD;strokeColor=#147EBA;` |
| Subnet data | same with `fillColor=#F3E5F5;strokeColor=#7b1fa2;` |
| Subnet mgmt | same with `fillColor=#ECEFF1;strokeColor=#455a64;` |
| Subnet firewall/transit | same with `fillColor=#FFEBEE;strokeColor=#c62828;` |
| Trust zone (page 05) | `rounded=1;container=1;html=1;fillColor=<tier fill>;strokeColor=<tier stroke>;strokeWidth=2;dashed=1;verticalAlign=top;fontStyle=1;` |

Official AWS group stencils (`shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.group_vpc2;` etc.) may be used instead — fetch them with `search_shapes("aws group vpc")`, then append `infraType=…;container=1;`.

## 4. Edge Semantics (legend required on every page)

| Meaning | Style |
|---|---|
| Data / user traffic | `strokeColor=#1565c0;strokeWidth=2;` |
| Control / management | `strokeColor=#455a64;dashed=1;` |
| Replication / backup | `strokeColor=#7b1fa2;dashed=1;dashPattern=1 3;strokeWidth=2;` (label RPO) |
| Hybrid / inter-cloud circuit | `infraType=circuit;strokeColor=#E91E63;strokeWidth=3;fontStyle=1;` (label `DX 10G · ASN 64512`) |
| VPN backup | `infraType=circuit;strokeColor=#E91E63;strokeWidth=2;dashed=1;` |
| Denied path | `strokeColor=#e53935;dashed=1;endArrow=cross;` |

---

## 5. Page Layout Recipes (canvas 2400×1500 unless noted)

- **Title block** (all pages): x=20,y=20, 520×70, `infraType=title;rounded=1;fillColor=#263238;fontColor=#ffffff;align=left;spacingLeft=12;` value `<b>System — Page</b><br>v1.0 · <date> · <author>`.
- **Legend** (all pages): x=1860,y=20, 520×150 container with sample edges/fills, `infraType=legend`.

| Page | Layout |
|---|---|
| 01 Overview | Users/branches/internet top band (y=120). Three cloud boundaries side-by-side (y=260, each ~720×900, x=20/800/1580) — or 2 clouds + on-prem bottom band. Colo/exchange hub centred at bottom (y=1200) connecting all clouds with pink circuit edges. Regions as dashed containers inside clouds, hub+spokes as small boxes. |
| 02 Network/IP | One row per cloud (height ~420). Inside: hub VPC left (firewall + transit subnets), spokes right, each spoke VPC → AZ columns → tiered subnets with CIDR labels. Attachment edges hub↔spokes. IP summary table (draw.io `shape=table`) bottom right. |
| 03 Hybrid/DNS | Left: on-prem DC (routers, firewalls, DNS servers). Centre: colo/exchange with redundant routers (2 locations). Right: cloud edge gateways (DX GW / ER gateway / Cloud Router) stacked. Below: DNS resolver flow — on-prem DNS ⇄ inbound/outbound resolver endpoints with numbered steps. |
| 04 Edge | Left-to-right: users → global DNS/GSLB → CDN+WAF+DDoS → regional LBs/API GW → ingress controllers. Bottom lane: egress path workloads → NAT → egress firewall/proxy → internet. |
| 05 Security | Concentric/side-by-side trust zones: Internet → DMZ → App → Data → Management; NGFW icons on each boundary; IdP top with federation edges into each cloud; KMS/HSM & secrets bottom; PAM/bastion in mgmt zone. |
| 06 Compute | Per cloud: cluster container with node-pool boxes (system/general/GPU/spot) per AZ, ingress, mesh gateways (east-west link between clusters), registry, serverless. GitOps controller drawn with control edges. |
| 07 Data/DR | Primary region left, DR region/cloud right; DBs, caches, object stores mirrored; replication edges labelled `async · RPO 5m`; backup vault with immutable copy; failover trigger (GSLB) top. Include RPO/RTO table. |
| 08 Observability/Gov | Sources (all clouds, clusters, network logs) left → collectors/OTel → central log archive + SIEM + metrics/tracing centre → alerting/ITSM right. Bottom band: IaC repo → pipeline (policy-as-code, plan) → per-cloud state/accounts; FinOps tool fed by billing exports. |

Spacing: ≥40 px between sibling containers, ≥20 px padding inside containers, icon resources 60×60 with label below (`verticalLabelPosition=bottom;verticalAlign=top;`).

---

## 6. Verified Stencil Styles (from `search_shapes`, drawio MCP)

Append `infraType=…;` as needed. Re-run `search_shapes` for anything else.

| Component | Style (exact) | Size |
|---|---|---|
| AWS Direct Connect | `sketch=0;points=[[0,0,0],[0.25,0,0],[0.5,0,0],[0.75,0,0],[1,0,0],[0,1,0],[0.25,1,0],[0.5,1,0],[0.75,1,0],[1,1,0],[0,0.25,0],[0,0.5,0],[0,0.75,0],[1,0.25,0],[1,0.5,0],[1,0.75,0]];outlineConnect=0;fontColor=#232F3E;fillColor=#8C4FFF;strokeColor=#ffffff;dashed=0;verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=12;fontStyle=0;aspect=fixed;shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.direct_connect;` | 78×78 |
| AWS Internet Gateway | `sketch=0;outlineConnect=0;fontColor=#232F3E;gradientColor=none;fillColor=#8C4FFF;strokeColor=none;dashed=0;verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=12;fontStyle=0;aspect=fixed;pointerEvents=1;shape=mxgraph.aws4.internet_gateway;` | 78×78 |
| AWS NAT Gateway | same as Internet Gateway with `shape=mxgraph.aws4.nat_gateway;` | 78×78 |
| AWS TGW route-table attachment | `…shape=mxgraph.aws4.cloud_wan_transit_gateway_route_table_attachment;` (same prefix as IGW) | 78×78 |
| Azure ExpressRoute Circuits | `image;aspect=fixed;html=1;align=center;fontSize=12;image=https://app.diagrams.net/img/lib/azure2/networking/ExpressRoute_Circuits.svg;` | 70×64 |
| Azure Firewall Manager | `image;aspect=fixed;html=1;align=center;fontSize=12;image=https://app.diagrams.net/img/lib/azure2/networking/Azure_Firewall_Manager.svg;` | 70×60 |
| Azure Firewall Policy | `image;aspect=fixed;html=1;align=center;fontSize=12;image=https://app.diagrams.net/img/lib/azure2/networking/Azure_Firewall_Policy.svg;` | 68×49 |
| Azure Virtual WAN | `shape=image;html=1;verticalAlign=top;verticalLabelPosition=bottom;labelBackgroundColor=default;imageAspect=0;aspect=fixed;image=https://icons.diagrams.net/assets/azure/1/Virtual_WAN.svg` | 36×36 (scale to 60) |
| Azure VPN Gateway | `shape=image;html=1;verticalAlign=top;verticalLabelPosition=bottom;labelBackgroundColor=default;imageAspect=0;aspect=fixed;image=https://icons.diagrams.net/assets/azure/1/VPN_Gateway.svg` | 54×60 |
| GCP Cloud Interconnect / Cloud Router | Long inline-SVG styles — fetch with `search_shapes("gcp cloud interconnect cloud router")` and paste verbatim. | 40×40 |

Azure icons from `app.diagrams.net/img/lib/azure2/...` follow a predictable path (`networking/`, `compute/`, `containers/`, `databases/`, `security/`) but **confirm with `search_shapes`** before use. AWS 4 icons follow `shape=mxgraph.aws4.<name>` or `resIcon=mxgraph.aws4.<name>` — e.g. `eks`, `rds`, `s3`, `cloudfront`, `waf`, `route_53`, `network_firewall_endpoints` — confirm each.
