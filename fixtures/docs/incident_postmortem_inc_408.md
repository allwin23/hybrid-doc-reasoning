<!-- page: 1 -->
# Postmortem Report: Incident INC-408 (EU-Central Auth Degradation)

## 1. Incident Summary
On August 14, 2026, Incident INC-408 caused elevated 502/504 errors for EU-Central API tenants for 23 minutes.

### 1.1 Root Cause Chain
Incident INC-408 was triggered by a burst of unindexed tenant audit scans that saturated Redis-Cluster-EU memory past 94%. Because Auth-Token-Service depends on Redis-Cluster-EU for token revocation lookups, cache evictions forced synchronous fallback queries to Postgres-Control-DB, exhausting connection pools.

## 2. Impacted Services and Mitigation
### 2.1 Downstream Blast Radius
Edge-Router-EU experienced request queueing as Auth-Token-Service p99 latency spiked above 1,400 ms. Incident INC-408 impacts EU-Central Enterprise Tenants and delayed webhook delivery pipelines.

<!-- page: 2 -->
### 2.2 Remediation and Long-Term Fixes
Incident INC-408 was mitigated by Adaptive-Rate-Limiter emergency throttling and deploying Dedicated-Revocation-Shard.

#### 2.2.1 Follow-Up Action Items
| Action ID | Deliverable | Owner Team | Target Date | Status |
| --- | --- | --- | --- | --- |
| ACT-408-1 | Isolate revocation keys on Dedicated-Revocation-Shard | Core-Data-Platform-Team | 2026-09-01 | Completed |
| ACT-408-2 | Add circuit breaker on Auth-Token-Service fallback | Identity-Core-Squad | 2026-09-10 | Completed |
| ACT-408-3 | Enforce Envoy-Edge-Proxy tenant burst cap | Traffic-Infra-Team | 2026-09-15 | Completed |
