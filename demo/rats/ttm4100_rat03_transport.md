<!-- Demo: TTM4100 RAT 3, for class on 3 December: the live tRAT. -->

# RAT 3 · Transport layer
date: 2026-12-03

## 1
Which service does UDP add on top of IP?

- [x] Process-to-process delivery using port numbers
- [ ] Reliable, in-order delivery
- [ ] Congestion control
- [ ] Flow control

## 2
A TCP socket on a server that handles many clients is identified by

- [ ] the destination port number only
- [x] source IP, source port, destination IP and destination port
- [ ] the destination IP address only
- [ ] the source port number only

## 3
A stop-and-wait sender uses a link with $R = 1$ Gbit/s, packets of $L = 8000$ bits and $\mathrm{RTT} = 30$ ms. Its utilization $U = \frac{L/R}{\mathrm{RTT} + L/R}$ is about

- [ ] $0.27$
- [ ] $0.027$
- [x] $0.00027$
- [ ] $0.0027$

## 4
A pipelined sender on a link with $R = 1$ Gbit/s, $L = 8000$ bits and $\mathrm{RTT} = 30$ ms has utilization $U = \frac{N\,L/R}{\mathrm{RTT} + L/R}$ for a window of $N$ packets. Roughly how large must $N$ be for $U \approx 1$?

- [ ] $N \approx 375$
- [x] $N \approx 3750$
- [ ] $N \approx 37\,500$
- [ ] $N \approx 30$

## 5
In Go-Back-N, when the timer expires the sender

- [ ] retransmits only the oldest unacknowledged packet
- [ ] halves its window
- [ ] closes the connection
- [x] retransmits all packets that are sent but not yet acknowledged

## 6
With $k = 3$ bit sequence numbers, the largest window Selective Repeat can safely use is

- [ ] $7$
- [ ] $8$
- [x] $4$
- [ ] $3$

## 7
TCP updates $\mathrm{EstimatedRTT} \leftarrow (1-\alpha)\,\mathrm{EstimatedRTT} + \alpha\,\mathrm{SampleRTT}$ with $\alpha = 0.125$. If $\mathrm{EstimatedRTT} = 100$ ms and a new $\mathrm{SampleRTT} = 180$ ms, the new $\mathrm{EstimatedRTT}$ is

- [x] $110$ ms
- [ ] $140$ ms
- [ ] $180$ ms
- [ ] $90$ ms

## 8
TCP fast retransmit resends a segment before its timer expires when the sender receives

- [ ] no ACK within one RTT
- [ ] a single duplicate ACK
- [ ] an ACK with receive window $0$
- [x] three duplicate ACKs

## 9
A TCP Reno sender has $\mathrm{cwnd} = 16$ MSS when a timeout occurs. Afterwards

- [ ] $\mathrm{ssthresh} = 16$ MSS and $\mathrm{cwnd} = 8$ MSS
- [ ] $\mathrm{ssthresh} = 8$ MSS and $\mathrm{cwnd} = 8$ MSS
- [x] $\mathrm{ssthresh} = 8$ MSS and $\mathrm{cwnd} = 1$ MSS
- [ ] $\mathrm{ssthresh} = 16$ MSS and $\mathrm{cwnd} = 1$ MSS

## 10
A long-lived TCP flow's window saws between $W/2$ and $W$, so its average throughput is about $\frac{3}{4}\cdot\frac{W}{\mathrm{RTT}}$. With $W = 40$ segments of $1500$ bytes and $\mathrm{RTT} = 100$ ms, the average throughput is about

- [ ] $4.8$ Mbit/s
- [x] $3.6$ Mbit/s
- [ ] $0.36$ Mbit/s
- [ ] $2.4$ Mbit/s
