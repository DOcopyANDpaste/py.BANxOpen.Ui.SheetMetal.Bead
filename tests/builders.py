"""Builders for the Bead tool tests: a copy of the ones SheetMetal's tests use (Phase 2 merges the libraries)."""

from __future__ import annotations

from banxopen.sheetmetal import (
    BEAD_DOMAIN,
    BEAD_FEATURE_NOUN,
    BeadOnBody,
    BeadSpecRow,
    BeadSpecStatus,
    RequirementUser,
    SheetMetalAllowance,
    SheetMetalMaterialColumns,
    SheetMetalMaterialRow,
    SheetMetalMaterialTable,
    SheetMetalRequirement,
)

STANDARD = "XX_Standard"


def spec_row(
    spec_id: str,
    thickness: float = 0.02,
    *grades: str,
    height: float = 0.625,
    radius: float = 0.245,
    die_radius: float = 0.188,
    width: float = 0.625,
    standard: str = STANDARD,
    workbook: str = "B1005010",
) -> BeadSpecRow:
    """A SPEC row allowing `grades` among the workbook columns 2024-O, 5052-O, 7075-T6 (in that order)."""
    return BeadSpecRow(
        standard,
        workbook,
        spec_id,
        radius,
        width,
        height,
        die_radius,
        thickness,
        {g: g in grades for g in ("2024-O", "5052-O", "7075-T6")},
    )


def table_row(
    name: str,
    physical: str,
    grade: str,
    thickness: float = 0.02,
    standard: str = "XX_Standard",
    bend_radius: str = "0.06",
) -> SheetMetalMaterialRow:
    return SheetMetalMaterialRow(
        name,
        standard,
        standard,
        physical,
        grade,
        thickness,
        bend_radius,
        0,
        {
            SheetMetalMaterialColumns.STANDARD.upper(): standard,
            SheetMetalMaterialColumns.PHYSICAL_MATERIAL_NAME.upper(): physical,
            SheetMetalMaterialColumns.SHEET_METAL_MATERIAL.upper(): grade,
        },
    )


def aluminum_table(*extra: SheetMetalMaterialRow) -> SheetMetalMaterialTable:
    """Aluminum 2024-O (two rows: 0.020, then 0.032), 5052-O and 7075-T6 (YY_Standard) have rows; "Titanium Grade 5"
    has none."""
    return SheetMetalMaterialTable(
        (
            table_row("2024-O_0.020", "Aluminum 2024-O", "2024-O"),
            table_row("5052-O_0.020", "Aluminum 5052-O", "5052-O"),
            table_row("2024-O_0.032", "Aluminum 2024-O", "2024-O", thickness=0.032),
            table_row("7075-T6_0.020", "Aluminum 7075-T6", "7075-T6", standard="YY_Standard"),
            *extra,
        )
    )


def stamped(key: str, name: str, spec_id: str, *family: BeadSpecRow) -> BeadOnBody:
    return BeadOnBody(key, name, BeadSpecStatus.STAMPED, STANDARD, spec_id, family)


def matched(key: str, name: str, spec_id: str, *family: BeadSpecRow) -> BeadOnBody:
    return BeadOnBody(key, name, BeadSpecStatus.MATCHED, STANDARD, spec_id, family)


def unmatched(key: str, name: str) -> BeadOnBody:
    return BeadOnBody(key, name, BeadSpecStatus.UNMATCHED, None, None)


def requirement(spec_id: str, built: float, *grades_or_family: str | BeadSpecRow) -> SheetMetalRequirement:
    """Allowing only `grades` at the built thickness, or what a `family` of rows marks YES."""
    rows = [g for g in grades_or_family if isinstance(g, BeadSpecRow)]
    allowance = (
        SheetMetalAllowance.from_family(rows, built)
        if rows
        else SheetMetalAllowance.at_built_thickness(built, (g for g in grades_or_family if isinstance(g, str)))
    )
    return SheetMetalRequirement(
        BEAD_DOMAIN, BEAD_FEATURE_NOUN, STANDARD, spec_id, allowance, (RequirementUser("101", "BEAD(1)"),), "B1005010"
    )
