"""Small synthetic sysfs tree, independent of the production model database."""

from pathlib import Path

DEVICE = Path("devices/platform/acer-wmi")
MODULE = Path("module/linuwu_sense")
PROVIDER = Path("class/platform-profile/platform-profile-0")
PARAMETERS = {
    "force_series": "0",
    "force_caps": "-1",
    "predator_v4": "N",
    "nitro_v4": "N",
    "experimental_ph315_predator_v4": "N",
    "ec_raw_mode": "N",
}


def attach(root):
    """Create a simulated PHN16-71 binding without assuming any controls exist."""
    dmi = root / "class/dmi/id"
    dmi.mkdir(parents=True)
    (dmi / "sys_vendor").write_text("Acer\n")
    (dmi / "product_name").write_text("Predator PHN16-71\n")
    module = root / MODULE
    (module / "parameters").mkdir(parents=True)
    (module / "initstate").write_text("live\n")
    (module / "srcversion").write_text("168E4B20C273E3937117FDF\n")
    for name, value in PARAMETERS.items():
        (module / "parameters" / name).write_text(value + "\n")
    device = root / DEVICE
    (device / "driver").mkdir(parents=True)
    (device / "driver/module").symlink_to(module)
    (device / "predator_sense").mkdir()
    provider = root / PROVIDER
    provider.mkdir(parents=True)
    (provider / "name").write_text("acer-wmi\n")
    (provider / "device").symlink_to(device)


def set_family(root, *, nitro):
    """Switch both the model and the existing control files as a unit."""
    model = "Nitro AN16-41" if nitro else "Predator PHN16-71"
    (root / "class/dmi/id/product_name").write_text(model + "\n")
    predator, nitro_group = (root / DEVICE / name for name in ("predator_sense", "nitro_sense"))
    old, new = (predator, nitro_group) if nitro else (nitro_group, predator)
    if old.exists():
        old.rename(new)


def detach(root):
    """Remove Acer evidence from discovery paths in the temporary tree."""
    for path in (PROVIDER, DEVICE, MODULE):
        (root / path).rename(root / path.name)
