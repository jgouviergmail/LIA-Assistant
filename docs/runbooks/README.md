# LIA Runbooks

**Version**: 1.1
**Last Updated**: 2026-12-04
**Maintainer**: SRE Team

---

## Overview

This directory contains operational runbooks for troubleshooting and resolving incidents in the LIA production environment. Each runbook provides:

- Alert definition and thresholds
- User-facing and ops-facing symptoms
- Diagnostic procedures with copy-paste ready commands
- Immediate mitigation strategies
- Root cause analysis and permanent fixes
- Escalation paths and incident response guidance

---

## Quick Reference

### Alert → Runbook Mapping

This table is rendered from the rule file: never edit it by hand. After a rule
changes, `python scripts/observability/runbook_index.py --fix` re-renders it, and
`task lint:observability` refuses an index that is not the rule file's.

<!-- alert-index:start (rendered by scripts/observability/runbook_index.py) -->

The 78 alerts Prometheus loads (`alerts-core.yml`, ADR-119), critical first.
Nothing else can fire.

| Alert | Severity | Component | What it says | Runbook |
|-------|----------|-----------|--------------|---------|
| **AlertmanagerDown** | Critical | observability | Alertmanager is down — notifications are NOT being delivered | [AlertmanagerDown.md](alerts/AlertmanagerDown.md) |
| **ApiNotReady** | Critical | api | The API runs but cannot serve requests | [ApiNotReady.md](alerts/ApiNotReady.md) |
| **BackupFailed** | Critical | backup | PostgreSQL backup sidecar unhealthy | [BackupFailed.md](alerts/BackupFailed.md) |
| **BackupStale** | Critical | backup | No usable PostgreSQL backup since the expected time | [BackupStale.md](alerts/BackupStale.md) |
| **ChatTurnsFailing** | Critical | agents | N conversation turns failed in the last hour | [ChatTurnsFailing.md](alerts/ChatTurnsFailing.md) |
| **ContainerRestartLoop** | Critical | container | Container {name} is restart-looping | [ContainerDown.md](alerts/ContainerDown.md) |
| **DatabaseDown** | Critical | postgresql | PostgreSQL is down | [DatabaseDown.md](alerts/DatabaseDown.md) |
| **DiskSpaceCritical** | Critical | storage | Disk space critical on {mountpoint} | [DiskSpaceCritical.md](alerts/DiskSpaceCritical.md) |
| **EffectLedgerUnavailable** | Critical | effects | The effect ledger is failing to record what the assistant does | [EffectLedgerUnavailable.md](alerts/EffectLedgerUnavailable.md) |
| **HighErrorRate** | Critical | api | High HTTP 5xx error rate | [HighErrorRate.md](alerts/HighErrorRate.md) |
| **InstanceSpendCeilingReached** | Critical | billing | The instance's daily spend ceiling is refusing model calls | [InstanceSpendCeilingReached.md](alerts/InstanceSpendCeilingReached.md) |
| **LLMAPIFailureRateHigh** | Critical | llm | Most model calls are failing | [LLMAPIFailureRateHigh.md](alerts/LLMAPIFailureRateHigh.md) |
| **LedgerChainBroken** | Critical | effects | A transparency register was altered outside the application | [LedgerChainBroken.md](alerts/LedgerChainBroken.md) |
| **PublicEndpointDown** | Critical | tunnel | Public endpoint unreachable (tunnel down?) | [PublicEndpointDown.md](alerts/PublicEndpointDown.md) |
| **RedisConnectionPoolExhaustion** | Critical | redis | Redis connection pool exhausted — API degrading | [RedisConnectionPoolExhaustion.md](alerts/RedisConnectionPoolExhaustion.md) |
| **RedisDown** | Critical | redis | Redis is down | [RedisDown.md](alerts/RedisDown.md) |
| **RedisPersistenceFailing** | Critical | redis | Redis can no longer write to disk | [RedisPersistenceFailing.md](alerts/RedisPersistenceFailing.md) |
| **ServiceDown** | Critical | api | LIA API is down | [ServiceDown.md](alerts/ServiceDown.md) |
| **TransparencyRegisterNotOpen** | Critical | effects | Consultations were recorded by nobody | [TransparencyRegisterNotOpen.md](alerts/TransparencyRegisterNotOpen.md) |
| **TunnelOriginOutagesRepeated** | Critical | tunnel | The tunnel keeps losing an origin | [TunnelOriginOutagesRepeated.md](alerts/TunnelOriginOutagesRepeated.md) |
| **TunnelServerErrorRate** | Critical | tunnel | Users receive server errors through the tunnel | [TunnelServerErrorRate.md](alerts/TunnelServerErrorRate.md) |
| **AlertNotificationsFailing** | Warning | observability | Alert notifications by {integration} are failing | [AlertNotificationsFailing.md](alerts/AlertNotificationsFailing.md) |
| **ApiWorkerMemoryHigh** | Warning | api | API worker {pid} holds N MB of heap | [ApiWorkerMemoryHigh.md](alerts/ApiWorkerMemoryHigh.md) |
| **BackgroundJobFailing** | Warning | scheduler | The background job {job_name} keeps failing | [BackgroundJobFailing.md](alerts/BackgroundJobFailing.md) |
| **CertificateExpirySoon** | Warning | tunnel | Public TLS certificate expires soon | [PublicEndpointDown.md](alerts/PublicEndpointDown.md) |
| **ChatFirstAnswerSlow** | Warning | agents | N answers took too long to start in the last hour | [AgentsTTFTViolation.md](alerts/AgentsTTFTViolation.md) |
| **CheckpointOperationsFailing** | Warning | conversations | Conversation checkpoint {operation} operations are failing | [CheckpointOperationsFailing.md](alerts/CheckpointOperationsFailing.md) |
| **ContainerMemoryNearLimit** | Warning | container | Container {name} near its memory limit | [ContainerMemoryNearLimit.md](alerts/ContainerMemoryNearLimit.md) |
| **ConversationCleanupDelayed** | Warning | conversations | A retired discussion runtime still needs cleanup | [ConversationLifecycle.md](alerts/ConversationLifecycle.md) |
| **ConversationCleanupSnapshotStale** | Warning | conversations | The discussion cleanup snapshot is stale | [ConversationLifecycle.md](alerts/ConversationLifecycle.md) |
| **ConversationExecutionRecoveryRequired** | Warning | conversations | A discussion execution remains in recovery | [ConversationLifecycle.md](alerts/ConversationLifecycle.md) |
| **DatabaseBoundReached** | Warning | postgresql | A PostgreSQL bound ended a statement or a session ({bound}) | [DatabaseBoundReached.md](alerts/DatabaseBoundReached.md) |
| **DevOpsRecoveryStalled** | Warning | devops | The operations runs' recovery pass no longer completes its rounds | [DevOpsRuns.md](alerts/DevOpsRuns.md) |
| **DevOpsRunOutcomeUntold** | Warning | devops | N operations run(s) closed, their outcome told to nobody | [DevOpsRuns.md](alerts/DevOpsRuns.md) |
| **DevOpsRunStuckOpen** | Warning | devops | An operations run has been open for N | [DevOpsRuns.md](alerts/DevOpsRuns.md) |
| **EffectLedgerClaimedOrphans** | Warning | effects | N effect(s) stuck in CLAIMED | [EffectLedgerClaimedOrphans.md](alerts/EffectLedgerClaimedOrphans.md) |
| **EmbeddingOperationsFailing** | Warning | llm | Embeddings are failing after their retries | [EmbeddingOperationsFailing.md](alerts/EmbeddingOperationsFailing.md) |
| **ExternalAccessAuthRefusalsHigh** | Warning | auth | N external access calls refused for their key in the last hour | [ExternalAccessAuthRefusalsHigh.md](alerts/ExternalAccessAuthRefusalsHigh.md) |
| **GlobalRateLimitDegraded** | Warning | api | HTTP abuse protection degraded — Redis checks failing open | [GlobalRateLimitDegraded.md](alerts/GlobalRateLimitDegraded.md) |
| **GoogleApiCallsUnaccounted** | Warning | connectors | Google Maps Platform calls completing unaccounted on {api_name} | [GoogleApiCallsUnaccounted.md](alerts/GoogleApiCallsUnaccounted.md) |
| **HighMemoryUsage** | Warning | host | Host memory is N % used | [HighMemoryUsage.md](alerts/HighMemoryUsage.md) |
| **LLMCacheWriteLifetimeUnreported** | Warning | agents | Streamed Claude responses writing to the prompt cache without their lifetime on {model} | [LLMCacheWriteLifetimeUnreported.md](alerts/LLMCacheWriteLifetimeUnreported.md) |
| **LLMCallsWithoutUsage** | Warning | agents | LLM calls completing without token usage on {node_name} | [LLMCallsWithoutUsage.md](alerts/LLMCallsWithoutUsage.md) |
| **LedgerNotaryStalled** | Warning | effects | The oldest unsealed register row is N old | [LedgerNotaryStalled.md](alerts/LedgerNotaryStalled.md) |
| **LiaMailboxSweepStalled** | Warning | lia_mailbox | The sweep of LIA's own mailbox has not run for 30m | [LiaMailbox.md](alerts/LiaMailbox.md) |
| **LiaMailboxVerdictBlockUnread** | Warning | lia_mailbox | LIA's mailbox set aside N e-mail(s) it could not prove: {reason} | [LiaMailbox.md](alerts/LiaMailbox.md) |
| **LifetimeMetricsStale** | Warning | observability | The gauges read from the database no longer move | [LifetimeMetricsStale.md](alerts/LifetimeMetricsStale.md) |
| **LogsNotDelivered** | Warning | observability | Log lines are lost before Loki stores them | [LogsNotDelivered.md](alerts/LogsNotDelivered.md) |
| **MailAnalysisModelFailing** | Warning | mail_analysis | The inbox analysis asked its models in 6 h and got no usable answer (N) | [MailAnalysisModelFailing.md](alerts/MailAnalysisModelFailing.md) |
| **OAuthCallbacksRefused** | Warning | auth | N {provider} OAuth callbacks refused in the last hour | [OAuthCallbacksRefused.md](alerts/OAuthCallbacksRefused.md) |
| **OOMKillDetected** | Warning | host | The kernel OOM-killed a process | [OOMKillDetected.md](alerts/OOMKillDetected.md) |
| **ObservabilityScrapeTargetMissing** | Warning | observability | Scrape target {job} is down | [ContainerDown.md](alerts/ContainerDown.md) |
| **OrphanWorkRecovered** | Warning | api | {work} work left by a dead worker was freed in the last hour | [ConversationLifecycle.md](alerts/ConversationLifecycle.md) |
| **OutOfTurnRunsFailing** | Warning | agents | N {surface} runs failed in 6 hours | [OutOfTurnRunsFailing.md](alerts/OutOfTurnRunsFailing.md) |
| **PasswordResetAbuse** | Warning | auth | N password-reset requests refused in the last hour | [PasswordResetAbuse.md](alerts/PasswordResetAbuse.md) |
| **PhoneIngestionDeliveryUncertain** | Warning | ingestion | A phone notice has an uncertain delivery result | [PhoneIngestionDeliveryUncertain.md](alerts/PhoneIngestionDeliveryUncertain.md) |
| **PostgresConnectionsNearLimit** | Warning | postgresql | PostgreSQL connections near max_connections | [PostgresConnectionsNearLimit.md](alerts/PostgresConnectionsNearLimit.md) |
| **ProductAggregatesStale** | Warning | product | The product aggregates were last refreshed N ago | [ProductAggregatesStale.md](alerts/ProductAggregatesStale.md) |
| **PrometheusDegraded** | Warning | observability | Prometheus is not doing its alerting job ({fault}) | [PrometheusDegraded.md](alerts/PrometheusDegraded.md) |
| **PushWakeSweepStalled** | Warning | push | Push wakes are queued and none is served | [PushWakeSweepStalled.md](alerts/PushWakeSweepStalled.md) |
| **RadioNewsroomStalled** | Warning | radio | The radio newsroom last ran to its end N ago | [RadioNewsroomStalled.md](alerts/RadioNewsroomStalled.md) |
| **RagSourceRecoveryLoop** | Warning | rag | RAG source syncs are recovered over and over ({job_type}) | [RagSourceRecoveryLoop.md](alerts/RagSourceRecoveryLoop.md) |
| **RecurrenceLedgerSilent** | Warning | habits | Recurrence ledger recorded nothing in 7 days (N human actionable turns) | [RecurrenceLedgerSilent.md](alerts/RecurrenceLedgerSilent.md) |
| **RegistrationBurst** | Warning | auth | N accounts created in the last hour | [RegistrationBurst.md](alerts/RegistrationBurst.md) |
| **ResidentSessionsFailing** | Warning | resident | An account lived in by a model failed N sessions in a row | [ResidentSessionsFailing.md](alerts/ResidentSessionsFailing.md) |
| **SandboxEgressProxyDown** | Warning | sandbox | Sandbox egress proxy is down while network runs are enabled | [SandboxEgressProxyDown.md](alerts/SandboxEgressProxyDown.md) |
| **SemanticLinkRefusedAtExecution** | Warning | agents | Chained values refused for their meaning at execution | [SemanticLinkRefusedAtExecution.md](alerts/SemanticLinkRefusedAtExecution.md) |
| **SemanticToolSelectorNotReady** | Warning | llm | An API worker has run without semantic tool ranking for 30 minutes | [SemanticToolSelectorNotReady.md](alerts/SemanticToolSelectorNotReady.md) |
| **StructuredOutputFormRefused** | Warning | llm | {provider} refused the request shape of {schema} | [StructuredOutputFormRefused.md](alerts/StructuredOutputFormRefused.md) |
| **SystemKnowledgeIndexationFailing** | Warning | rag | System knowledge base is no longer being updated | [SystemKnowledgeIndexationFailing.md](alerts/SystemKnowledgeIndexationFailing.md) |
| **ToolFamilyMissing** | Warning | agents | The API started without the tools of {module} | [ToolFamilyMissing.md](alerts/ToolFamilyMissing.md) |
| **TracesNotDelivered** | Warning | observability | Spans are lost before Tempo stores them | [TracesNotDelivered.md](alerts/TracesNotDelivered.md) |
| **TransparencyRegisterGrowth** | Warning | effects | Register {table} holds NB | [TransparencyRegisterGrowth.md](alerts/TransparencyRegisterGrowth.md) |
| **TunnelMetricsStale** | Warning | tunnel | The tunnel's traffic is no longer read | [TunnelMetricsStale.md](alerts/TunnelMetricsStale.md) |
| **TurnstileUnavailable** | Warning | auth | N bot checks Cloudflare did not answer in the last 15 minutes | [TurnstileUnavailable.md](alerts/TurnstileUnavailable.md) |
| **WeatherAlertsNotDelivered** | Warning | weather_alerts | Weather alerts met facts in 6 h and delivered none (N) | [WeatherAlertsNotDelivered.md](alerts/WeatherAlertsNotDelivered.md) |
| **WebAnswerRefused** | Warning | web | A page refused an answer its own server sent | [WebAnswerRefused.md](alerts/WebAnswerRefused.md) |
| **AlertingHeartbeat** | None | observability | The alerting chain is alive | [AlertingHeartbeat.md](alerts/AlertingHeartbeat.md) |

### Troubleshooting guides no alert points at

14 pages describe a failure no rule watches under that name. Each says so
at its head; its thresholds and expressions describe rule files removed on 2026-12-04.

- [AgentsRouterLatencyHigh.md](alerts/AgentsRouterLatencyHigh.md)
- [AgentsRouterLowConfidenceHigh.md](alerts/AgentsRouterLowConfidenceHigh.md)
- [AgentsStreamingErrorRateHigh.md](alerts/AgentsStreamingErrorRateHigh.md)
- [CheckpointSaveSlowCritical.md](alerts/CheckpointSaveSlowCritical.md)
- [CriticalDatabaseConnections.md](alerts/CriticalDatabaseConnections.md)
- [CriticalLatencyP99.md](alerts/CriticalLatencyP99.md)
- [DailyCostBudgetExceeded.md](alerts/DailyCostBudgetExceeded.md)
- [HighCPUUsage.md](alerts/HighCPUUsage.md)
- [HighConversationResetRate.md](alerts/HighConversationResetRate.md)
- [HighDatabaseConnections.md](alerts/HighDatabaseConnections.md)
- [PKCEValidationFailures.md](alerts/PKCEValidationFailures.md)
- [RedisRateLimitCheckLatencyHigh.md](alerts/RedisRateLimitCheckLatencyHigh.md)
- [RedisRateLimitErrors.md](alerts/RedisRateLimitErrors.md)
- [RedisRateLimitHighHitRate.md](alerts/RedisRateLimitHighHitRate.md)

<!-- alert-index:end -->

---

## Diagnostic Scripts

Automated diagnostic scripts are available in `../../infrastructure/observability/scripts/`:

| Script | Purpose | Runbook |
|--------|---------|---------|
| `diagnose_api_errors.sh` | API error diagnostics | [HighErrorRate.md](../runbooks/alerts/HighErrorRate.md) |
| `diagnose_api_latency.sh` | API latency analysis | [CriticalLatencyP99.md](../runbooks/alerts/CriticalLatencyP99.md) |
| `diagnose_db_connections.sh` | Database connection pool | [CriticalDatabaseConnections.md](../runbooks/alerts/CriticalDatabaseConnections.md) |
| `diagnose_llm_api.sh` | LLM API health | [LLMAPIFailureRateHigh.md](../runbooks/alerts/LLMAPIFailureRateHigh.md) |
| `diagnose_disk_space.sh` | Disk space analysis | [DiskSpaceCritical.md](../runbooks/alerts/DiskSpaceCritical.md) |
| `diagnose_container_health.sh` | Container status | [ContainerDown.md](../runbooks/alerts/ContainerDown.md) |
| `diagnose_agents_performance.sh` | Agent routing performance | [AgentsRouterLatencyHigh.md](../runbooks/alerts/AgentsRouterLatencyHigh.md) |
| `diagnose_checkpoint_performance.sh` | Checkpoint save latency | [CheckpointSaveSlowCritical.md](../runbooks/alerts/CheckpointSaveSlowCritical.md) |
| `diagnose_oauth_security.sh` | OAuth/PKCE validation | [PKCEValidationFailures.md](../runbooks/alerts/PKCEValidationFailures.md) |
| `diagnose_database_health.sh` | PostgreSQL health | [DatabaseDown.md](../runbooks/alerts/DatabaseDown.md) |
| `diagnose_service_health.sh` | API service health | [ServiceDown.md](../runbooks/alerts/ServiceDown.md) |
| `diagnose_llm_costs.sh` | LLM cost analysis | [DailyCostBudgetExceeded.md](../runbooks/alerts/DailyCostBudgetExceeded.md) |
| `diagnose_agents_streaming.sh` | Streaming error diagnostics | [AgentsStreamingErrorRateHigh.md](../runbooks/alerts/AgentsStreamingErrorRateHigh.md) |

### Usage

```bash
# Navigate to scripts directory
cd infrastructure/observability/scripts

# Make scripts executable (first time only)
chmod +x *.sh

# Run diagnostics
./diagnose_api_errors.sh          # Basic diagnostics
./diagnose_api_errors.sh --detailed  # Extended analysis
```

---

## For On-Call Engineers

### When You Get Paged

1. **Check AlertManager**: Identify the specific alert firing
2. **Find the runbook**: Use the table above to locate the appropriate runbook
3. **Quick health check**: Run the corresponding diagnostic script (if available)
4. **Follow the runbook**: Execute diagnostic steps, then mitigation
5. **Communicate**: Update incident channel with status
6. **Escalate if needed**: Follow escalation path in runbook

### Example Incident Response Flow

```
1. Alert: HighErrorRate fires
2. Find runbook: docs/runbooks/alerts/HighErrorRate.md
3. Run diagnostics: ./diagnose_api_errors.sh
4. Quick check shows: DB connection pool at 95%
5. Immediate mitigation: Kill idle connections (runbook section 5.1)
6. Root cause: Connection leak in new code deployment
7. Permanent fix: Rollback deployment, fix code (runbook section 5.2)
8. Post-incident: Create incident report (runbook section 11)
```

---

## Runbook Structure

All runbooks follow a consistent 15-section structure:

1. **Alert Definition** - PromQL query, thresholds, labels
2. **Symptoms** - What users/ops see
3. **Possible Causes** - Ranked by likelihood with verification
4. **Diagnostic Steps** - Quick check (<2min) + deep dive (5-10min)
5. **Resolution Steps** - Immediate mitigation + root cause fix
6. **Related Dashboards & Queries** - Grafana links, PromQL
7. **Related Runbooks** - Cross-references
8. **Common Patterns & Known Issues** - Historical knowledge
9. **Escalation** - When + who + template
10. **Post-Incident Actions** - Immediate/short-term/long-term
11. **Incident Report Template** - Structured documentation
12. **Additional Resources** - Links to docs, tools
13. **Runbook Metadata** - Version, last updated, reviewers
14. **Validation Checklist** - Production readiness
15. **Notes** - Safety warnings, performance considerations

---

## Monitoring & Alerting

### Prometheus
- **URL**: `http://localhost:9090`
- **Alerts**: `http://localhost:9090/alerts`
- **Targets**: `http://localhost:9090/targets`

### Grafana
- **URL**: `http://localhost:3000`
- **Default credentials**: admin/admin
- **Key dashboards**:
  - Infrastructure Overview: `http://localhost:3000/d/03-infra-resources`
  - Database Monitoring: `http://localhost:3000/d/03-infra-resources`
  - LLM Cost Monitoring: `http://localhost:3000/d/05-llm-tokens-cost`

### AlertManager
- **URL**: `http://localhost:9093` (host port 9094 in dev/prod compose)
- **Configuration**: templates in `infrastructure/observability/alertmanager/`, rendered at container start from `ALERTMANAGER_*` env vars — see [ALERTING.md](../technical/ALERTING.md) (ADR-119)

---

## LIA Architecture Reference

### Components
- **API**: FastAPI (Python 3.14) on port 8000
- **Database**: PostgreSQL 16 with SQLAlchemy ORM
- **Cache/Rate Limiting**: Redis
- **LLM**: Anthropic Claude (Opus/Sonnet/Haiku)
- **Agents**: LangGraph multi-agent orchestration
- **Monitoring**: Prometheus + Grafana
- **Alerting**: AlertManager

### Key Directories
```
apps/api/src/
├── core/              # Configuration, dependencies
├── domains/
│   ├── agents/        # LangGraph agents
│   ├── auth/          # OAuth/PKCE
│   └── connectors/    # Google API clients
└── infrastructure/
    ├── database/      # PostgreSQL, sessions
    ├── llm/           # Anthropic client, caching
    ├── observability/ # Metrics, logging, tracing
    └── rate_limiting/ # Redis rate limiter
```

### Common Commands

**Check services**:
```bash
docker-compose ps
docker-compose logs [service] --tail=100
```

**Database**:
```bash
docker-compose exec postgres psql -U lia
```

**Redis**:
```bash
docker-compose exec redis redis-cli
```

**Metrics**:
```bash
curl http://localhost:8000/metrics
curl "http://localhost:9090/api/v1/query?query=[promql]"
```

---

## Contributing to Runbooks

### When to Update a Runbook
- After resolving an incident with new learnings
- When discovering new root causes
- After implementing permanent fixes
- When alert thresholds change

### Update Process
1. Read the runbook before the incident (if possible)
2. Follow the runbook during the incident
3. Document deviations or gaps
4. Update runbook after incident resolution
5. Submit changes for peer review
6. Update "Last Updated" and "Change History"

### Quality Standards
- All commands must be copy-paste ready
- All code examples must be complete (no placeholders)
- All PromQL queries must be tested
- All SQL queries must work on PostgreSQL 16
- All bash commands must handle errors gracefully

---

## Escalation Contacts

### Level 1 - On-Call Engineer (0-15 minutes)
- **Who**: Primary on-call SRE
- **When**: Initial incident response
- **Channel**: #incidents Slack channel

### Level 2 - Senior Engineer / Team Lead (15-30 minutes)
- **Who**: Infrastructure Lead, Database Admin, Security Lead
- **When**: Complex issues, unclear root cause, multiple systems affected
- **Channel**: Escalation via PagerDuty

### Level 3 - Executive (30+ minutes)
- **Who**: CTO, VP Engineering
- **When**: Business impact decisions, major outages, data loss risk
- **Channel**: Direct phone escalation

---

## Resources

### Internal Documentation
- [Architecture Overview](../architecture/README.md)
- [Database Schema](../technical/DATABASE_SCHEMA.md)
- [API Documentation](../guides/GUIDE_API.md)
- [Deployment Guide](../guides/GUIDE_DEPLOYMENT.md)

### External Links
- [Prometheus Documentation](https://prometheus.io/docs/)
- [Grafana Documentation](https://grafana.com/docs/)
- [PostgreSQL Manual](https://www.postgresql.org/docs/16/index.html)
- [Anthropic API Reference](https://docs.anthropic.com/)
- [LangGraph Documentation](https://python.langchain.com/docs/langgraph)

### Incident Management
- **Incident Channel**: #incidents (Slack)
- **Post-Mortem Template**: templates/post-mortem.md
- **Incident Reports**: incidents/

---

## Maintenance

### Runbook Review Schedule
- **Monthly**: Review all runbooks for accuracy
- **Quarterly**: Update alert thresholds based on SLIs
- **After Major Incidents**: Update affected runbooks immediately
- **After Deployments**: Verify commands still work

### Validation Checklist
Before marking a runbook as production-ready:
- [ ] Alert definition verified in `alerts-core.yml.template`
- [ ] All commands tested in staging
- [ ] All SQL queries tested against PostgreSQL 16
- [ ] Prometheus queries validated
- [ ] Grafana dashboard links confirmed
- [ ] Escalation contacts verified
- [ ] Diagnostic script created (if applicable)
- [ ] Peer review completed (2+ reviewers)
- [ ] Security review completed (if scripts modify data)

---

## Support

For questions or issues with runbooks:
- **Slack**: #sre-team
- **Email**: sre@lia.example.com
- **GitHub**: [Issues](https://github.com/jgouviergmail/LIA-Assistant/issues)

---

**Last reviewed**: 2025-11-22
**Next review**: 2025-12-22
**Maintained by**: SRE Team

## Phone ingestion and SMS

- [SMS ingestion recovery](SMS_INGESTION_RECOVERY.md) — source authority, key rewrap, index repair and restore reconciliation.
- [Uncertain phone delivery](alerts/PhoneIngestionDeliveryUncertain.md) — terminal unknown outcomes and duplicate-risk handling.
