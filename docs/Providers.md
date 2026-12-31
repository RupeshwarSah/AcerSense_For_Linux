# Optional platform support

Discovery is offline. The hardware panel identifies the current family and interfaces, explains absent bindings and links to upstream guidance on request. Use trusted distribution packages. Review compatibility, signatures, changes and rollback before approving installation separately. Vane never installs vendor utilities. Modules registered in vane/backends/vendor.py can advise and veto capabilities. They cannot grant privileged access.

[Framework's component matrix](https://knowledgebase.frame.work/framework-component-linux-support-matrix-B1gwmFtPgg) describes differences between generations. Only an actual [ChromeOS EC hwmon](https://docs.kernel.org/hwmon/cros_ec_hwmon.html) channel supplies EC telemetry. No raw EC or PWM access. See ASUS.md, Lenovo.md, Brands.md and Limits.md for other evidence.

Vane checks selected active systemd units without starting them. Power and charging avoid TLP and competing profile daemons. Fans yield to fancontrol, NBFC, CoolerControl, thinkfan, legiond or asusd. Lighting yields to known OpenRGB services, legiond or asusd. Run only one controller per setting. Vane refreshes state after external changes. Personal scripts and renamed processes may go undetected. Vane does not inspect unrelated processes.

Avoid V3 profile controls on Alienware and HP WMI. Linux 7.0 can map Performance to G-Mode or a Turbo flag. V4 rejects these ambiguous providers in both helper paths. Legion third-party modules also veto profiles and brightness.
