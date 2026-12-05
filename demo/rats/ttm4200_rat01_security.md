<!-- Demo: TTM4200 RAT 1, the tRAT that had to be cancelled (the Wi-Fi went down). -->
name: Security basics
date: 2026-11-26
rat_number: 1
---
## Which property does a **message authentication code** (MAC) give the receiver?

- [ ] Confidentiality
- [x] Integrity and authenticity
- [ ] Non-repudiation towards a third party
- [ ] Availability

## Alice sends Bob a message encrypted with **Bob's public key**. Who can read it?

- [ ] Anyone who has Bob's public key
- [ ] Only Alice
- [x] Only someone with Bob's private key
- [ ] Anyone who has Alice's private key

## A password is stored as $h(\text{salt} \parallel \text{password})$. What does the salt protect against?

- [ ] Someone reading the password in transit
- [x] Precomputed tables shared across many accounts
- [ ] A user choosing a short password
- [ ] Brute force against one account

> Rainbow tables. The salt is not secret.

## TLS 1.3 uses an ephemeral Diffie–Hellman exchange. This gives

- [x] forward secrecy
- [ ] a smaller certificate
- [ ] protection against a compromised CA
- [ ] no need for a handshake

## How many keys does a block cipher with a key of $k = 128$ bits have?

- [ ] $128$
- [ ] $128^2$
- [x] $2^{128}$
- [ ] $2^{64}$

## Which attack does a **nonce** in a protocol message mainly stop?

- [ ] Eavesdropping
- [x] Replay
- [ ] Denial of service
- [ ] Phishing
