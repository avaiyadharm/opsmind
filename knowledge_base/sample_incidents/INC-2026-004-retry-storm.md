# Incident Report INC-2026-004: Network spike from client retry storm

## Summary
Inbound network traffic on cache-01 increased 25x for 3 minutes, together with CPU at 90% and many `ETIMEDOUT` errors in application logs.

## Root cause
A downstream payment API slowed down; clients retried immediately without backoff, multiplying the request rate (retry storm).

## Resolution
Added exponential backoff with jitter and a circuit breaker in the client library. Traffic returned to baseline once the downstream recovered.
