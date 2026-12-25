"""Design tokens and QSS stylesheet following WCAG 2.1 AA contrast & utility hierarchy."""

from __future__ import annotations

COLORS = {
    "bg_canvas": "#121417",
    "bg_surface": "#1B1F24",
    "bg_elevated": "#232830",
    "bg_hover": "#282E38",
    "bg_selected": "#1B283C",
    "bg_disabled": "#22272E",
    "border_subtle": "#2C333D",
    "border_strong": "#3F4856",
    "border_focus": "#60A5FA",
    "text_primary": "#F1F5F9",
    "text_secondary": "#94A3B8",
    "text_muted": "#64748B",
    "text_disabled": "#6B7280",
    "accent_primary": "#2563EB",
    "accent_primary_hover": "#1D4ED8",
    "accent_primary_pressed": "#1E40AF",
    "accent_danger": "#DC2626",
    "accent_danger_hover": "#B91C1C",
    "accent_danger_pressed": "#991B1B",
    "accent_success": "#22C55E",
    "accent_success_bg": "#132A1C",
    "accent_success_border": "#1F5132",
    "accent_warning": "#F59E0B",
    "accent_warning_bg": "#2A2112",
    "accent_warning_border": "#5C4318",
    "accent_danger_bg": "#2B1618",
    "accent_danger_border": "#64262A",
    "accent_info": "#38BDF8",
    "accent_info_bg": "#122634",
    "accent_info_border": "#1E4B68",
}

MONO_FONT_FAMILY = "JetBrains Mono, DejaVu Sans Mono, Liberation Mono, monospace"
SANS_FONT_FAMILY = "Inter, Noto Sans, Roboto, DejaVu Sans, sans-serif"


def build_stylesheet() -> str:
    c = COLORS
    return f"""
    QWidget {{
        background-color: {c['bg_canvas']};
        color: {c['text_primary']};
        font-family: {SANS_FONT_FAMILY};
        font-size: 13px;
    }}

    QMainWindow {{
        background-color: {c['bg_canvas']};
    }}

    QScrollArea {{
        border: none;
        background: transparent;
    }}

    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}

    QScrollBar:vertical {{
        background: {c['bg_canvas']};
        width: 8px;
        margin: 0px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical {{
        background: {c['border_strong']};
        min-height: 28px;
        border-radius: 4px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {c['text_muted']};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}

    /* Header Bar */
    QFrame#HeaderBar {{
        background-color: {c['bg_surface']};
        border-bottom: 1px solid {c['border_subtle']};
    }}

    QLabel#AppTitle {{
        font-size: 16px;
        font-weight: 700;
        color: {c['text_primary']};
        background: transparent;
    }}

    QLabel#DryRunPill {{
        background-color: {c['accent_warning_bg']};
        color: {c['accent_warning']};
        border: 1px solid {c['accent_warning_border']};
        border-radius: 4px;
        padding: 3px 8px;
        font-size: 11px;
        font-weight: 700;
    }}

    /* Typography roles */
    QLabel#PageTitle {{
        font-size: 20px;
        font-weight: 700;
        color: {c['text_primary']};
        background: transparent;
    }}

    QLabel#PageSubtitle {{
        font-size: 13px;
        color: {c['text_secondary']};
        background: transparent;
    }}

    QLabel#SectionLabel {{
        font-size: 12px;
        font-weight: 600;
        color: {c['text_secondary']};
        text-transform: uppercase;
        letter-spacing: 0.5px;
        background: transparent;
    }}

    QLabel#MonoValue {{
        font-family: {MONO_FONT_FAMILY};
        color: {c['text_primary']};
        background: transparent;
    }}

    QLabel#MonoMuted {{
        font-family: {MONO_FONT_FAMILY};
        font-size: 12px;
        color: {c['text_secondary']};
        background: transparent;
    }}

    QLabel#HelperText {{
        font-size: 12px;
        color: {c['text_secondary']};
        background: transparent;
    }}

    QLabel#ErrorText {{
        font-size: 12px;
        color: #FCA5A5;
        background: transparent;
    }}

    /* Cards & Surfaces */
    QFrame#SurfaceCard {{
        background-color: {c['bg_surface']};
        border: 1px solid {c['border_subtle']};
        border-radius: 10px;
    }}

    QFrame#TelemetryCard {{
        background-color: {c['bg_surface']};
        border: 1px solid {c['border_subtle']};
        border-radius: 8px;
    }}

    QFrame#WarningBanner {{
        background-color: {c['accent_warning_bg']};
        border: 1px solid {c['accent_warning_border']};
        border-radius: 8px;
    }}

    QFrame#DangerBanner {{
        background-color: {c['accent_danger_bg']};
        border: 1px solid {c['accent_danger_border']};
        border-radius: 8px;
    }}

    QFrame#SuccessBanner {{
        background-color: {c['accent_success_bg']};
        border: 1px solid {c['accent_success_border']};
        border-radius: 8px;
    }}

    /* Drive Cards */
    QFrame#DriveCard {{
        background-color: {c['bg_surface']};
        border: 1px solid {c['border_subtle']};
        border-radius: 10px;
    }}
    QFrame#DriveCard[selectable="true"]:hover {{
        background-color: {c['bg_elevated']};
        border: 1px solid {c['border_strong']};
    }}
    QFrame#DriveCard[selected="true"] {{
        background-color: {c['bg_selected']};
        border: 2px solid {c['accent_primary']};
    }}
    QFrame#DriveCard[blocked="true"] {{
        background-color: #16191D;
        border: 1px solid #242930;
    }}

    /* Badges */
    QLabel[badge="ready"] {{
        background-color: {c['accent_success_bg']};
        color: {c['accent_success']};
        border: 1px solid {c['accent_success_border']};
        border-radius: 4px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel[badge="warning"] {{
        background-color: {c['accent_warning_bg']};
        color: {c['accent_warning']};
        border: 1px solid {c['accent_warning_border']};
        border-radius: 4px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel[badge="blocked"] {{
        background-color: {c['accent_danger_bg']};
        color: #FCA5A5;
        border: 1px solid {c['accent_danger_border']};
        border-radius: 4px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel[badge="neutral"] {{
        background-color: {c['bg_elevated']};
        color: {c['text_secondary']};
        border: 1px solid {c['border_subtle']};
        border-radius: 4px;
        padding: 2px 7px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel[badge="info"] {{
        background-color: {c['accent_info_bg']};
        color: {c['accent_info']};
        border: 1px solid {c['accent_info_border']};
        border-radius: 4px;
        padding: 2px 8px;
        font-size: 11px;
        font-weight: 600;
    }}

    /* Buttons */
    QPushButton {{
        background-color: {c['bg_elevated']};
        color: {c['text_primary']};
        border: 1px solid {c['border_strong']};
        border-radius: 6px;
        padding: 8px 16px;
        font-weight: 600;
        min-height: 20px;
    }}
    QPushButton:hover {{
        background-color: {c['bg_hover']};
    }}
    QPushButton:focus {{
        border: 2px solid {c['border_focus']};
    }}
    QPushButton:disabled {{
        background-color: {c['bg_disabled']};
        color: {c['text_disabled']};
        border: 1px solid #2A3038;
    }}

    QPushButton[variant="primary"] {{
        background-color: {c['accent_primary']};
        color: #FFFFFF;
        border: 1px solid {c['accent_primary']};
    }}
    QPushButton[variant="primary"]:hover {{
        background-color: {c['accent_primary_hover']};
        border-color: {c['accent_primary_hover']};
    }}
    QPushButton[variant="primary"]:pressed {{
        background-color: {c['accent_primary_pressed']};
    }}
    QPushButton[variant="primary"]:disabled {{
        background-color: {c['bg_disabled']};
        color: {c['text_disabled']};
        border: 1px solid #2A3038;
    }}

    QPushButton[variant="danger"] {{
        background-color: {c['accent_danger']};
        color: #FFFFFF;
        border: 1px solid {c['accent_danger']};
    }}
    QPushButton[variant="danger"]:hover {{
        background-color: {c['accent_danger_hover']};
        border-color: {c['accent_danger_hover']};
    }}
    QPushButton[variant="danger"]:pressed {{
        background-color: {c['accent_danger_pressed']};
    }}
    QPushButton[variant="danger"]:disabled {{
        background-color: {c['bg_disabled']};
        color: {c['text_disabled']};
        border: 1px solid #2A3038;
    }}

    QPushButton[variant="ghost"] {{
        background-color: transparent;
        color: {c['text_secondary']};
        border: 1px solid {c['border_subtle']};
    }}
    QPushButton[variant="ghost"]:hover {{
        background-color: {c['bg_elevated']};
        color: {c['text_primary']};
    }}

    /* Segmented toggle buttons */
    QPushButton[segmented="true"] {{
        background-color: {c['bg_surface']};
        color: {c['text_secondary']};
        border: 1px solid {c['border_subtle']};
        border-radius: 6px;
        padding: 7px 12px;
        font-weight: 500;
    }}
    QPushButton[segmented="true"]:hover {{
        background-color: {c['bg_elevated']};
        color: {c['text_primary']};
    }}
    QPushButton[segmented="true"]:checked {{
        background-color: {c['bg_selected']};
        color: {c['text_primary']};
        border: 1px solid {c['accent_primary']};
        font-weight: 600;
    }}
    QPushButton[segmented="true"]:disabled {{
        background-color: #171A1F;
        color: #4B5563;
        border: 1px solid #232830;
    }}

    QComboBox {{
        background-color: {c['bg_elevated']};
        color: {c['text_primary']};
        border: 1px solid {c['border_strong']};
        border-radius: 6px;
        padding: 5px 26px 5px 10px;
        font-size: 12px;
        font-weight: 600;
    }}
    QComboBox:hover {{
        background-color: {c['bg_hover']};
        border-color: {c['text_muted']};
    }}
    QComboBox:focus {{
        border: 2px solid {c['border_focus']};
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: top right;
        width: 22px;
        border-left: 1px solid {c['border_subtle']};
    }}
    QComboBox::down-arrow {{
        width: 0px;
        height: 0px;
        border-left: 4px solid transparent;
        border-right: 4px solid transparent;
        border-top: 5px solid {c['text_secondary']};
    }}
    QComboBox QAbstractItemView {{
        background-color: {c['bg_elevated']};
        color: {c['text_primary']};
        border: 1px solid {c['border_strong']};
        selection-background-color: {c['accent_primary']};
        selection-color: #FFFFFF;
        padding: 4px;
    }}

    /* Crisp Radio Buttons (WCAG-visible unchecked & checked indicators) */
    QRadioButton {{
        spacing: 8px;
        color: {c['text_primary']};
        background: transparent;
    }}
    QRadioButton:disabled {{
        color: {c['text_disabled']};
    }}
    QRadioButton::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 10px;
        border: 2px solid {c['border_strong']};
        background-color: {c['bg_canvas']};
    }}
    QRadioButton::indicator:hover {{
        border-color: {c['border_focus']};
    }}
    QRadioButton::indicator:checked {{
        width: 10px;
        height: 10px;
        border-radius: 10px;
        border: 5px solid {c['accent_primary']};
        background-color: #FFFFFF;
    }}
    QRadioButton::indicator:disabled {{
        border: 2px solid #2C333D;
        background-color: #16191D;
    }}

    /* Inputs */
    QLineEdit {{
        background-color: {c['bg_elevated']};
        color: {c['text_primary']};
        border: 1px solid {c['border_strong']};
        border-radius: 6px;
        padding: 8px 12px;
        selection-background-color: {c['accent_primary']};
    }}
    QLineEdit:focus {{
        border: 2px solid {c['border_focus']};
    }}
    QLineEdit:disabled {{
        background-color: {c['bg_disabled']};
        color: {c['text_disabled']};
    }}

    /* Progress Bar */
    QProgressBar {{
        background-color: {c['bg_elevated']};
        border: 1px solid {c['border_subtle']};
        border-radius: 5px;
        height: 10px;
        text-align: center;
    }}
    QProgressBar::chunk {{
        background-color: {c['accent_primary']};
        border-radius: 4px;
    }}
    """
