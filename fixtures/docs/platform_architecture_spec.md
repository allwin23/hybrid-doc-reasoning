<!-- page: 1 -->
# Nimbus Cloud Platform Architecture Specification v4.2

## 1. Control Plane Overview
The Nimbus control plane orchestrates multi-region API traffic, identity verification, and stateful session storage across US-East and EU-Central availability zones.

### 1.1 Edge Ingress and Routing
All external HTTPS requests enter through Envoy-Edge-Proxy. Envoy-Edge-Proxy routes traffic to Edge-Router-EU for European tenants and Edge-Router-US for North American tenants.

#### 1.1.1 Regional Failover Policy
During regional degradation, Edge-Router-EU depends on Health-Probe-Controller for active-passive DNS drain. Automatic failover triggers only when three consecutive 10-second probes report HTTP 503.

### 1.2 Identity and Token Verification
Edge-Router-EU routes to Auth-Token-Service for JWT signature validation and tenant scope hydration before upstream dispatch.

<!-- page: 2 -->
## 2. Data and Cache Tier

### 2.1 Session Cache Architecture
Auth-Token-Service depends on Redis-Cluster-EU for low-latency revocation list checks and sliding session state.

#### 2.1.1 Eviction and Memory Limits
Redis-Cluster-EU uses `volatile-lru` eviction with a 64 GB memory ceiling per shard. When memory utilization exceeds 88%, non-TTL metadata keys are flagged by Sentinel-Watchdog.

### 2.2 Persistent Metadata Store
Long-lived tenant configuration and billing quotas are stored in Postgres-Control-DB, which replicates asynchronously to Postgres-Read-Replica-EU.

### 2.3 Service Ownership and Escalation
Redis-Cluster-EU is owned by Core-Data-Platform-Team. Auth-Token-Service is owned by Identity-Core-Squad. Envoy-Edge-Proxy and Edge-Router-EU are owned by Traffic-Infra-Team.

<!-- page: 3 -->
## 3. Regional SLA Targets and Capacity Table

The production tier enforces stricter tail latency budgets than the sandbox environment.

| Region | Tier | Target p95 (ms) | Target p99 (ms) | Max Failover Time |
| --- | --- | --- | --- | --- |
| EU-Central | Production | 42 ms | 85 ms | 30 seconds |
| US-East | Production | 38 ms | 78 ms | 25 seconds |
| EU-Central | Sandbox | 140 ms | 310 ms | 180 seconds |
| AP-South | Production | 55 ms | 115 ms | 45 seconds |

### 3.1 Capacity Planning Notes
Production EU-Central maintains 35% warm headroom to absorb regional failover spikes without breaching the 85 ms p99 latency ceiling.
