"""Phase A design foundation, WCAG contrast, checkbox, elevation, and Dark Mode tests."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from PySide6.QtWidgets import QApplication, QCheckBox, QGraphicsDropShadowEffect, QWidget

import gramcred
from gramcred.presentation.design_system import (
    DARK_PALETTE,
    LIGHT_PALETTE,
    ElevationLevel,
    GramCredStyle,
    Themeable,
    ThemeEngine,
    ThemeMode,
    apply_elevation,
    clear_elevation,
    frameless_shadow_margin,
)
from gramcred.presentation.design_system.components.sidebar import Sidebar
from gramcred.presentation.design_system.components.status_bar import StatusBar
from gramcred.presentation.design_system.components.top_bar import TopBar
from gramcred.presentation.design_system.components.widgets import (
    Banner,
    KpiCard,
    StatusBadge,
)
from gramcred.presentation.design_system.tokens import Color, ColorPalette
from gramcred.presentation.pages.auth_dialogs import LoginDialog, RecoveryKeyDialog

if TYPE_CHECKING:
    from pytestqt.qtbot import QtBot


def _relative_luminance(color: Color) -> float:
    def _channel(value: int) -> float:
        s = value / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    return 0.2126 * _channel(color.r) + 0.7152 * _channel(color.g) + 0.0722 * _channel(color.b)


def _contrast_ratio(fg: Color, bg: Color) -> float:
    l1, l2 = sorted((_relative_luminance(fg), _relative_luminance(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def _blend(fg: Color, bg: Color) -> Color:
    alpha = fg.a / 255.0
    return Color(
        round(fg.r * alpha + bg.r * (1.0 - alpha)),
        round(fg.g * alpha + bg.g * (1.0 - alpha)),
        round(fg.b * alpha + bg.b * (1.0 - alpha)),
    )


@pytest.mark.unit
@pytest.mark.parametrize("palette", [LIGHT_PALETTE, DARK_PALETTE], ids=["light", "dark"])
class TestWcagContrastTokens:
    """Verify semantic foreground/background token contrast ratios."""

    def test_normal_text_meets_aa(self, palette: ColorPalette) -> None:
        normal_pairs = [
            ("text_primary/surface", palette.text_primary, palette.surface),
            ("text_primary/background", palette.text_primary, palette.background),
            ("text_secondary/surface", palette.text_secondary, palette.surface),
            ("text_secondary/background", palette.text_secondary, palette.background),
            ("text_tertiary/surface", palette.text_tertiary, palette.surface),
            ("text_tertiary/background", palette.text_tertiary, palette.background),
            ("text_tertiary/surface_sunken", palette.text_tertiary, palette.surface_sunken),
            ("text_tertiary/surface_elevated", palette.text_tertiary, palette.surface_elevated),
            ("primary/surface", palette.primary, palette.surface),
            ("text_on_primary/primary", palette.text_on_primary, palette.primary),
            ("success/success_subtle", palette.success, palette.success_subtle),
            ("warning/warning_subtle", palette.warning, palette.warning_subtle),
            ("danger/danger_subtle", palette.danger, palette.danger_subtle),
            ("info/info_subtle", palette.info, palette.info_subtle),
            ("sidebar_text/sidebar_bg", palette.sidebar_text, palette.sidebar_bg),
            ("sidebar_text_muted/sidebar_bg", palette.sidebar_text_muted, palette.sidebar_bg),
        ]
        for label, fg, bg in normal_pairs:
            ratio = _contrast_ratio(fg, bg)
            assert ratio >= 4.5, f"{label} contrast {ratio:.2f}:1 is below 4.5:1"

    def test_alpha_composited_sidebar_active_meets_aa(self, palette: ColorPalette) -> None:
        active_bg = _blend(palette.sidebar_active_bg, palette.sidebar_bg)
        ratio = _contrast_ratio(palette.sidebar_active_text, active_bg)
        assert ratio >= 4.5, f"sidebar_active_text contrast {ratio:.2f}:1 is below 4.5:1"

    def test_large_text_and_non_text_ui_meet_three_to_one(self, palette: ColorPalette) -> None:
        pairs = [
            ("large text_primary/surface", palette.text_primary, palette.surface),
            ("large primary/surface", palette.primary, palette.surface),
            ("border_control/surface", palette.border_control, palette.surface),
            ("border_control/background", palette.border_control, palette.background),
            ("border_control/surface_elevated", palette.border_control, palette.surface_elevated),
            ("border_focus/surface", palette.border_focus, palette.surface),
            ("sidebar_accent/sidebar_bg", palette.sidebar_accent, palette.sidebar_bg),
        ]
        for label, fg, bg in pairs:
            ratio = _contrast_ratio(fg, bg)
            assert ratio >= 3.0, f"{label} contrast {ratio:.2f}:1 is below 3.0:1"


@pytest.mark.ui
class TestCheckboxAndStyle:
    """Verify native GramCredStyle renders crisp, distinct checkbox states."""

    def test_theme_engine_installs_single_style_and_rethemes(self, qtbot: QtBot) -> None:
        del qtbot
        engine = ThemeEngine(mode=ThemeMode.LIGHT)
        engine.apply_to_app()
        app = QApplication.instance()
        assert isinstance(app, QApplication)
        first_style = engine.active_style
        assert isinstance(first_style, GramCredStyle)
        assert first_style.palette_tokens is LIGHT_PALETTE

        engine.set_mode(ThemeMode.DARK)
        assert engine.active_style is first_style
        assert first_style.palette_tokens is DARK_PALETTE

        # A second ThemeEngine instance must reuse the installed style cleanly
        engine2 = ThemeEngine(mode=ThemeMode.LIGHT)
        engine2.apply_to_app()
        assert engine2.active_style is first_style
        assert first_style.palette_tokens is LIGHT_PALETTE

    def test_checkbox_states_render_distinct_images(self, qtbot: QtBot) -> None:
        engine = ThemeEngine(mode=ThemeMode.DARK)
        engine.apply_to_app()

        cb = QCheckBox("Accept terms")
        cb.resize(200, 32)
        qtbot.addWidget(cb)
        cb.show()
        unchecked = cb.grab().toImage()

        cb.setChecked(True)
        checked = cb.grab().toImage()

        cb.setEnabled(False)
        disabled_checked = cb.grab().toImage()

        cb.setChecked(False)
        disabled_unchecked = cb.grab().toImage()

        assert unchecked != checked
        assert checked != disabled_checked
        assert unchecked != disabled_unchecked
        assert disabled_checked != disabled_unchecked

        engine.set_mode(ThemeMode.LIGHT)


@pytest.mark.ui
class TestThemeableAndElevation:
    """Verify Themeable protocol conformance and native Qt elevation helper."""

    def test_core_components_and_dialogs_implement_themeable(self, qtbot: QtBot) -> None:
        widgets = [
            Sidebar(),
            TopBar(),
            StatusBar(),
            Banner("Note"),
            KpiCard("Total", "0"),
            StatusBadge("OK", tone="success"),
            RecoveryKeyDialog("ABCD-1234", palette=DARK_PALETTE),
        ]
        for w in widgets:
            qtbot.addWidget(w)
            assert isinstance(w, Themeable), f"{type(w).__name__} must satisfy Themeable"

    def test_elevation_helper_attaches_updates_and_clears(self, qtbot: QtBot) -> None:
        w = QWidget()
        qtbot.addWidget(w)

        eff_light = apply_elevation(w, ElevationLevel.POPOVER, LIGHT_PALETTE)
        assert isinstance(eff_light, QGraphicsDropShadowEffect)
        light_alpha = eff_light.color().alpha()

        eff_dark = apply_elevation(w, ElevationLevel.MODAL, DARK_PALETTE)
        assert eff_dark is eff_light
        assert eff_dark.color().alpha() > light_alpha
        assert frameless_shadow_margin(ElevationLevel.MODAL) >= 24

        assert apply_elevation(w, ElevationLevel.NONE) is None
        assert w.graphicsEffect() is None
        clear_elevation(w)


@pytest.mark.ui
class TestDarkModeDialogs:
    """Verify auth dialogs accept active palette and retheme cleanly."""

    def test_recovery_key_dialog_respects_dark_and_rethemes(self, qtbot: QtBot) -> None:
        dlg = RecoveryKeyDialog("RK-TEST-0001-0002", palette=DARK_PALETTE)
        qtbot.addWidget(dlg)
        assert dlg._palette is DARK_PALETTE
        assert dlg._warning_banner._palette is DARK_PALETTE

        dlg.apply_theme(LIGHT_PALETTE)
        assert dlg._palette is LIGHT_PALETTE
        assert dlg._warning_banner._palette is LIGHT_PALETTE

    def test_login_dialog_respects_dark_palette(self, qtbot: QtBot) -> None:
        class _DummyAuth:
            pass

        dlg = LoginDialog(_DummyAuth(), "dev-1", palette=DARK_PALETTE)  # type: ignore[arg-type]
        qtbot.addWidget(dlg)
        assert dlg._palette is DARK_PALETTE
        assert not dlg._logo_label.pixmap().isNull()

        dlg._pw_toggle.setChecked(True)
        assert not dlg._pw_toggle.icon().isNull()
        assert dlg._palette is DARK_PALETTE

        dlg.apply_theme(LIGHT_PALETTE)
        assert dlg._palette is LIGHT_PALETTE

    def test_csv_import_dialog_uses_active_palette_and_rethemes(self, qtbot: QtBot) -> None:
        from types import SimpleNamespace

        from gramcred.presentation.pages.financials import _CsvImportDialog

        fake_preview = SimpleNamespace(
            total_rows=3,
            valid_count=1,
            duplicate_count=1,
            invalid_count=1,
            rows=[
                SimpleNamespace(
                    row_number=1,
                    occurred_on="2026-12-01",
                    tx_type="income",
                    status="valid",
                    amount_minor=10000,
                    error="",
                ),
                SimpleNamespace(
                    row_number=2,
                    occurred_on="2026-12-01",
                    tx_type="income",
                    status="duplicate",
                    amount_minor=10000,
                    error="Duplicate",
                ),
                SimpleNamespace(
                    row_number=3,
                    occurred_on="bad",
                    tx_type="",
                    status="invalid",
                    amount_minor=0,
                    error="Bad date",
                ),
            ],
        )

        class _FakeFinancials:
            def preview_csv_import(self, *_args: object, **_kwargs: object) -> object:
                return fake_preview

        fake_services = SimpleNamespace(financials=_FakeFinancials())
        dlg = _CsvImportDialog(
            fake_services,  # type: ignore[arg-type]
            SimpleNamespace(),  # type: ignore[arg-type]
            "ent-1",
            "acc-1",
            palette=DARK_PALETTE,
        )
        qtbot.addWidget(dlg)
        dlg._run_preview()

        c0, c1, c2 = (
            dlg._preview_table.item(0, 3),
            dlg._preview_table.item(1, 3),
            dlg._preview_table.item(2, 3),
        )
        assert c0 is not None and c1 is not None and c2 is not None
        assert c0.foreground().color().name() == DARK_PALETTE.success.hex()
        assert c1.foreground().color().name() == DARK_PALETTE.warning.hex()
        assert c2.foreground().color().name() == DARK_PALETTE.danger.hex()

        dlg.apply_theme(LIGHT_PALETTE)
        assert c0.foreground().color().name() == LIGHT_PALETTE.success.hex()
        assert c1.foreground().color().name() == LIGHT_PALETTE.warning.hex()
        assert c2.foreground().color().name() == LIGHT_PALETTE.danger.hex()


@pytest.mark.unit
def test_version_matches_authoritative_pyproject() -> None:
    """Runtime and packaging metadata must stay aligned with pyproject.toml."""
    root = Path(__file__).resolve().parents[2]
    data = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    expected = data["project"]["version"]
    assert expected == "0.1.0"
    assert gramcred.__version__ == expected

    version_info = (root / "packaging" / "version_info.txt").read_text(encoding="utf-8")
    assert f'StringStruct("ProductVersion", "{expected}")' in version_info
    assert f'StringStruct("FileVersion", "{expected}.0")' in version_info

    iss = (root / "packaging" / "gramcred.iss").read_text(encoding="utf-8")
    assert f'#define MyAppVersion "{expected}"' in iss
    assert f'#define MyAppDisplayVersion "{expected}"' in iss
    assert "0.1.0-dev" not in iss
