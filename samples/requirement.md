# Add rate limiting to the public API

## Problem
A small number of API keys send bursts that slow the public API down for everyone else. There is no per-key limit today, so one noisy integration can exhaust shared capacity.

## Goals
- Limit each API key to 100 requests per minute by default
- Reject requests over the limit with HTTP 429 and a Retry-After header
- Let operators override the limit for one API key without a deploy

## Non-goals
- Paid quota tiers or billing
- Limiting internal service-to-service traffic

## Constraints
- The limiter adds less than 5 ms to p99 latency
- The API must fail open if the counter store is unavailable

## Interfaces
- `GET /v1/limits/{api_key}`
- `PUT /v1/limits/{api_key}`
