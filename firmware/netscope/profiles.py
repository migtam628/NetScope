"""Product profiles: what each model of the NetScope line has fitted.

One engine and one touch UI serve every model.  A profile says which optional hardware a model carries, so the
engine lists only the tools that model can run, the simulator offers only the situations it can show, and the
UI draws no menu entry for a port that is not on the housing.

    X1   copper only: two RJ45 ports, no SFP+ cage, no visual fault locator.  The affordable model.
    X2   everything: copper ports, the SFP+ fiber port (Port C) and the visual fault locator, on the 8 inch screen.
    X0   no screen, used from a phone over Bluetooth; keeps the X2's ports (SFP+ and VFL).  The "X2 lite".

The VFL has no firmware yet: it is a proposed output (docs/16, docs/19) and nothing in the engine drives it.  The
flag is here so that a later VFL control appears on the models that have the laser and nowhere else.
"""
from __future__ import annotations

from dataclasses import dataclass

FEATURES = ("fiber", "vfl")


@dataclass(frozen=True)
class Profile:
    id: str
    model: str              # what the unit calls itself
    screen: bool            # has its own display (the X0 is used from a phone)
    fiber: bool = False     # SFP+ port (Port C) with its 10 Gb controller
    vfl: bool = False       # visual fault locator output

    @property
    def features(self) -> dict:
        return {f: bool(getattr(self, f)) for f in FEATURES}

    def has(self, feature: str | None) -> bool:
        """True when `feature` is fitted, or when nothing is required (None)."""
        return True if feature is None else bool(getattr(self, feature))


PROFILES: dict[str, Profile] = {
    "x1": Profile("x1", "NetScope X1", screen=True),
    "x2": Profile("x2", "NetScope X2", screen=True, fiber=True, vfl=True),
    "x0": Profile("x0", "NetScope X0", screen=False, fiber=True, vfl=True),
}
DEFAULT_PROFILE = "x1"


def get(profile: "str | Profile | None") -> Profile:
    if isinstance(profile, Profile):
        return profile
    key = (profile or DEFAULT_PROFILE).strip().lower()
    if key not in PROFILES:
        raise KeyError(f"unknown profile '{profile}' (choose from: {', '.join(PROFILES)})")
    return PROFILES[key]
