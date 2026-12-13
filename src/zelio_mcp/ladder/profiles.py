"""Controller profiles defining supported addresses and instruction subsets."""

from __future__ import annotations

import re
from dataclasses import dataclass

_ADDRESS_PATTERN = re.compile(r"^([A-Z]+)(\d+)$")


@dataclass(frozen=True)
class AddressRange:
    """Inclusive numeric range for a controller address prefix (e.g. I1..I6)."""

    prefix: str
    min_index: int
    max_index: int
    readable: bool
    writable: bool

    def contains(self, index: int) -> bool:
        return self.min_index <= index <= self.max_index


@dataclass(frozen=True)
class ControllerProfile:
    """Capability profile for a PLC controller or conservative software baseline."""

    profile_id: str
    display_name: str
    description: str
    supported_elements: frozenset[str]
    supported_timer_modes: frozenset[str]
    supported_counter_modes: frozenset[str]
    address_ranges: dict[str, AddressRange]
    max_rungs: int = 240
    max_nesting_depth: int = 4

    def parse_address(self, address: str) -> tuple[str, int] | None:
        """Parse an address like 'I1' into ('I', 1), or None if malformed."""
        match = _ADDRESS_PATTERN.match(address.strip().upper())
        if not match:
            return None
        return match.group(1), int(match.group(2))

    def validate_address(self, address: str) -> tuple[bool, str | None, AddressRange | None]:
        """Validate address format and range against this profile."""
        if address != address.strip().upper():
            return (
                False,
                f"Address '{address}' must be uppercase without surrounding whitespace.",
                None,
            )
        parsed = self.parse_address(address)
        if parsed is None:
            return (
                False,
                f"Malformed address '{address}'. Expected prefix + positive integer (e.g. I1, Q1).",
                None,
            )
        prefix, idx = parsed
        addr_range = self.address_ranges.get(prefix)
        if addr_range is None:
            allowed = ", ".join(sorted(self.address_ranges))
            return (
                False,
                f"Address prefix '{prefix}' in '{address}' is not supported by profile "
                f"'{self.profile_id}' (allowed prefixes: {allowed}).",
                None,
            )
        if not addr_range.contains(idx):
            return (
                False,
                f"Address '{address}' is out of range for profile '{self.profile_id}' "
                f"(valid {prefix}{addr_range.min_index}..{prefix}{addr_range.max_index}).",
                addr_range,
            )
        return True, None, addr_range


CONTROLLER_PROFILES: dict[str, ControllerProfile] = {
    "unknown": ControllerProfile(
        profile_id="unknown",
        display_name="Unknown / Conservative Baseline",
        description=(
            "Conservative baseline when physical PLC hardware is unknown. "
            "Permits only basic NO/NC contacts, standard coils, and parallel branches; "
            "disables timers, counters, and set/reset coils by default."
        ),
        supported_elements=frozenset(
            {"normally_open", "normally_closed", "coil", "parallel"}
        ),
        supported_timer_modes=frozenset(),
        supported_counter_modes=frozenset(),
        address_ranges={
            "I": AddressRange("I", 1, 6, readable=True, writable=False),
            "Q": AddressRange("Q", 1, 4, readable=True, writable=True),
            "M": AddressRange("M", 1, 8, readable=True, writable=True),
        },
        max_rungs=60,
    ),
    "generic_ladder": ControllerProfile(
        profile_id="generic_ladder",
        display_name="Generic Software Ladder Profile",
        description=(
            "Full software-only ladder profile for independent IR generation, validation, "
            "and simulation before targeting specific PLC hardware."
        ),
        supported_elements=frozenset(
            {
                "normally_open",
                "normally_closed",
                "coil",
                "set_coil",
                "reset_coil",
                "timer",
                "counter",
                "parallel",
            }
        ),
        supported_timer_modes=frozenset({"on_delay", "off_delay", "pulse"}),
        supported_counter_modes=frozenset({"up", "down"}),
        address_ranges={
            "I": AddressRange("I", 1, 16, readable=True, writable=False),
            "Q": AddressRange("Q", 1, 12, readable=True, writable=True),
            "M": AddressRange("M", 1, 56, readable=True, writable=True),
            "T": AddressRange("T", 1, 28, readable=True, writable=True),
            "C": AddressRange("C", 1, 28, readable=True, writable=True),
        },
        max_rungs=240,
    ),
    "zelio_sr2_12io": ControllerProfile(
        profile_id="zelio_sr2_12io",
        display_name="Zelio-Class 12 I/O Compact Profile (e.g., SR2B121BD)",
        description=(
            "Software profile modeling a 12-I/O compact smart relay (8 inputs I1..I8, "
            "4 relay outputs Q1..Q4, internal relays M1..M28, timers T1..T16, counters C1..C16)."
        ),
        supported_elements=frozenset(
            {
                "normally_open",
                "normally_closed",
                "coil",
                "set_coil",
                "reset_coil",
                "timer",
                "counter",
                "parallel",
            }
        ),
        supported_timer_modes=frozenset({"on_delay", "off_delay", "pulse"}),
        supported_counter_modes=frozenset({"up", "down"}),
        address_ranges={
            "I": AddressRange("I", 1, 8, readable=True, writable=False),
            "Q": AddressRange("Q", 1, 4, readable=True, writable=True),
            "M": AddressRange("M", 1, 28, readable=True, writable=True),
            "T": AddressRange("T", 1, 16, readable=True, writable=True),
            "C": AddressRange("C", 1, 16, readable=True, writable=True),
        },
        max_rungs=120,
    ),
    "zelio_sr3_26io": ControllerProfile(
        profile_id="zelio_sr3_26io",
        display_name="Zelio-Class 26 I/O Modular Profile (e.g., SR3B261BD)",
        description=(
            "Software profile modeling a 26-I/O expandable smart relay (16 inputs I1..I16, "
            "10 outputs Q1..Q10, internal relays M1..M56, timers T1..T28, counters C1..C28)."
        ),
        supported_elements=frozenset(
            {
                "normally_open",
                "normally_closed",
                "coil",
                "set_coil",
                "reset_coil",
                "timer",
                "counter",
                "parallel",
            }
        ),
        supported_timer_modes=frozenset({"on_delay", "off_delay", "pulse"}),
        supported_counter_modes=frozenset({"up", "down"}),
        address_ranges={
            "I": AddressRange("I", 1, 16, readable=True, writable=False),
            "Q": AddressRange("Q", 1, 10, readable=True, writable=True),
            "M": AddressRange("M", 1, 56, readable=True, writable=True),
            "T": AddressRange("T", 1, 28, readable=True, writable=True),
            "C": AddressRange("C", 1, 28, readable=True, writable=True),
        },
        max_rungs=240,
    ),
}


def get_controller_profile(profile_id: str | None) -> ControllerProfile | None:
    """Resolve a controller profile case-insensitively, or return None if unknown."""
    key = (profile_id or "unknown").strip().lower()
    aliases = {
        "sr2b121bd": "zelio_sr2_12io",
        "sr2": "zelio_sr2_12io",
        "sr3b261bd": "zelio_sr3_26io",
        "sr3": "zelio_sr3_26io",
    }
    resolved = aliases.get(key, key)
    return CONTROLLER_PROFILES.get(resolved)


def list_controller_profiles() -> list[ControllerProfile]:
    """Return all registered controller profiles."""
    return list(CONTROLLER_PROFILES.values())
