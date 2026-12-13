# 补充讲义：BBR 拥塞控制

传统的 Reno、CUBIC 等拥塞控制算法以丢包作为拥塞信号：发生丢包就认为网络拥塞，于是减小拥塞窗口。
在缓冲区很大的链路上，这种做法会把队列填满，造成排队时延升高（缓冲区膨胀）。

BBR（Bottleneck Bandwidth and Round-trip propagation time）不再把丢包当作拥塞信号，
而是持续测量两个量：

1. 瓶颈带宽 BtlBw：最近一段时间内观测到的最大投递速率；
2. 最小往返时延 RTprop：最近一段时间内观测到的最小 RTT。

BBR 让发送速率接近 BtlBw，并把在途数据量控制在 BtlBw × RTprop（带宽时延积 BDP）附近，
从而在占满带宽的同时尽量不在路由器里排队。

BBR 的运行分为四个阶段：Startup（指数增长探测带宽）、Drain（排空 Startup 阶段多余的排队）、
ProbeBW（周期性地以 1.25 倍和 0.75 倍速率探测带宽）和 ProbeRTT（定期降低在途数据以重新测量最小 RTT）。

课堂讨论：BBR 与 CUBIC 共存时，为什么可能出现带宽分配不公平？
