# Kafka consumer lag growing

Runbook ID: kafka-consumer-lag | Area: messaging | Default severity: SEV3 (SEV2 if data freshness SLO is breached)

## Symptoms
- Consumer group lag (messages behind the latest offset) grows for more than 15 minutes.
- Alert: `KafkaConsumerLagHigh`; downstream data (orders, notifications) arrives late.
- Consumers log frequent `Rebalancing`, `CommitFailedException`, or `max.poll.interval.ms exceeded`.

## Likely causes
- Producers sending more than consumers can process (traffic peak, backfill job).
- Slow processing per message: a slow database write or external call inside the consumer.
- Consumer group rebalancing in a loop, so no one consumes.
- Fewer consumer instances than partitions are needed; or one hot partition.

## Diagnosis
1. `kafka-consumer-groups --bootstrap-server <b> --describe --group <g>` to see lag per partition.
2. Lag on all partitions -> throughput problem; on one partition -> hot key / stuck consumer.
3. Check consumer logs for rebalances and poll interval timeouts.
4. Compare producer rate and consumer rate on the dashboard.

## Mitigation
- Scale the consumer deployment, up to the number of partitions.
- Increase `max.poll.interval.ms` or reduce `max.poll.records` if processing per batch is slow.
- Pause the backfill job that is flooding the topic.

## Remediation proposal
- Action: scale consumer deployment up to the partition count.
- Risk: low. Triggers one rebalance.
- Rollback: scale back to the original replica count.

## Escalation
Page the owning team if lag keeps growing 30 minutes after scaling.
