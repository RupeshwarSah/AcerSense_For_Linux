# Measurements on the PHN16-71

Ubuntu 26.04.1, Linux 7.0.0-56-generic, Intel Core i5-13500HX, GTK 4.22.4, Python 3.14.4. Each run used the development checkout with startup authentication, control requests, setup and preference saving disabled. Default two-second interval. Figures are single observations under the existing desktop workload. The native run used the GNOME desktop and Cairo, minimized after startup. Timings include imports up to first populated state, and the worker up to scheduling UI delivery. CPU is process CPU time divided by elapsed time, with 100% equal to one logical processor. Paused CPU was sampled for ten seconds.

| Session | Startup | Paused CPU | Monitoring CPU | Median and p95 worker | RSS in MiB |
| --- | ---: | ---: | ---: | --- | --- |
| GNOME minimized, 90 samples | 270 ms | 0.013% | 2.133% | 45.29 / 92.57 ms | 93.15 → 93.70 in 180 s |
| Private Broadway with Cairo, 90 samples | 302 ms | 0.014% | 5.077% | 42.62 / 89.80 ms | 106.76 → 399.32 in 180 s |
| Private Broadway renderer, 30 samples | 257 ms | 0.011% | 2.183% | 70.75 / 140.30 ms | 88.09 → 88.43 in 60 s |

The native process grew by 0.55 MiB. Its intermediate 30-second samples were 93.28, 93.40, 93.48, 93.52 and 93.56 MiB. The unobserved Broadway test display grew substantially with forced Cairo. The startup default now selects Broadway rendering for the Broadway test backend. Avoid forcing Cairo there. The two display tests differed in duration and load. They cannot isolate a specific toolkit defect.

The history-only accelerated test simulated 86,401 one-second samples. At 15 minutes, one hour, 12 hours and 24 hours, 901 samples remained, with 29.83, 29.84, 29.84 and 29.84 MiB RSS. The run took 0.363 s. This checks retention separately from the live GUI. A real multi-hour session, sustained high-load behavior and other machines remain untested.

Run `python3 -IB tools/history_bench.py` and `GSK_RENDERER=cairo python3 -IB tools/measure.py --minimize` as a normal desktop user. The private display comparison used a separate unprivileged gtk4-broadwayd and an abbreviated 60-second second run. The application caches CPU topology, PCI discovery and root filesystem usage. Active hardware controls are revalidated. Only recognized module names are probed after profiling. No continuous disk log is written.
