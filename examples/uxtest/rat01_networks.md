<!-- UX test, RAT 1: a clean quiz. It should import without anything to look at. -->
# RAT 1 · Computer networks
date: 2026-12-03

## 1
Which layer of the TCP/IP model is responsible for **end-to-end** delivery between processes?

- [ ] Network layer
- [x] Transport layer
- [ ] Link layer
- [ ] Application layer

> Kurose & Ross, chapter 3.1.

## 2
A sender transmits $L = 8000$ bits on a link with rate $R = 1$ Mbit/s. The transmission delay $L/R$ is

- [ ] $0.8$ ms
- [x] $8$ ms
- [ ] $80$ ms
- [ ] $8$ s

## 3
Which port does *HTTPS* use by default?

- [ ] `80`
- [x] `443`
- [ ] `8080`
- [ ] `21`
- [ ] `25`

## 4
UDP is

- [x] connectionless
- [ ] connection-oriented
- [ ] a link layer protocol

## 5
TCP's three-way handshake opens a connection with which segments, in order?

- [x] SYN, SYN-ACK, ACK
- [ ] SYN, ACK, FIN
- [ ] ACK, SYN, SYN-ACK
- [ ] SYN, FIN, ACK

## 6
How many hosts can an IPv4 subnet with prefix `/24` address?
Leave out the network and broadcast addresses.

- [ ] $256$
- [x] $254$
- [ ] $255$
- [ ] $2^{24}$

## 7
A stop-and-wait sender has utilization
$$U = \frac{L/R}{\mathrm{RTT} + L/R}$$
With $L/R = 8$ ms and $\mathrm{RTT} = 30$ ms, $U$ is about

- [ ] $0.27$
- [x] $0.21$
- [ ] $0.79$
- [ ] $0.08$

> 8 / (30 + 8) = 0.21

## 8
DNS translates host names into IP addresses.

- [x] True
- [ ] False
