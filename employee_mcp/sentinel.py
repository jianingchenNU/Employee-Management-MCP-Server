"""UNSET sentinel for partial-update parameters where `None` is itself a valid
value (SPEC §4.2: `manager_id: null` means "top-level, no manager") and must
stay distinguishable from "the caller didn't mention this field at all"."""

from __future__ import annotations


class Unset:
    __slots__ = ()

    def __repr__(self) -> str:
        return "UNSET"


UNSET = Unset()
