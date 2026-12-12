# Candidate change plan

Date/time with America/Chicago offset:
Change ID:
Responsible agent / reviewer:
Current authorization and scope:

## Hypothesis

State one falsifiable feature or packaging claim. Identify the checkpoint and observable result.

## Inputs and intended delta

| Input/member | Base SHA-256 | Expected output SHA-256 | Intended data/metadata change |
|---|---|---|---|
| Fill before testing | | | |

Record source pins, owner-supplied payload identity, intended archive changes, compressor/tool
versions and predicted fixed-read/tmpfs headroom. Do not put key contents or firmware bytes here.

## Pre-registered checks

| Check | Expected passing observation | Matched failing control | Evidence path |
|---|---|---|---|
| Base identity / layout | | | |
| Decrypt + ISO/member inspection | | | |
| Compressed/RAM/parser envelope | | | |
| Gate A original checker | | | |
| Gate B write/verify/replay | | | |
| Gate C intended app/hook identity | | | |
| Feature-specific behavior | | | |

Record the plan hash and tool hashes before the relevant batch. Keep post-test changes and the
reason for them explicit rather than rewriting the plan as if it predicted the observations.

## Model and coverage

List seeded environment, storage substitutions, hardware stand-ins, observer perturbations,
expected untested cases and physical questions. Declare which results would refute the claim.

## Decision

Complete after testing: observed results, control failures, worker/critic independence,
confirmed/likely/guess labels by claim, unchanged source pins, output hash and remaining gates.
No completed Gate D claim without a separately attributed physical observation.
