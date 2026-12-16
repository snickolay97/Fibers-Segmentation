"""Shared action colors. The image, class swatches and overlay colors are independent."""
from src.default_settings import APPEARANCE_DEFAULTS


def button_colors_enabled(preferences):
    """Resolve the display preference without modifying the saved profile."""
    default = APPEARANCE_DEFAULTS['button_colors']
    return default if preferences is None else preferences.value('appearance/button_colors', default, type=bool)


# Text/icon, resting fill, outline, hover fill, checked fill, checked hover.
LIGHT = {
    'add':    ('#146338', '#e9f8ee', '#81bd96', '#cff0db', '#147043', '#0d5d36'),
    'remove': ('#a42638', '#fff0f1', '#e49ba5', '#ffdade', '#b3243d', '#981b31'),
    'save':   ('#2254a4', '#edf4ff', '#93b8ed', '#d5e6ff', '#285db2', '#204b91'),
    'draw':   ('#623699', '#f5efff', '#b8a0e2', '#eaddff', '#7040b2', '#582d92'),
    'clear':  ('#884606', '#fff5df', '#dcac62', '#ffe8b6', '#944e06', '#773e05'),
}
DARK = {
    'add':    ('#8de9b1', '#17372d', '#397e5c', '#214e3b', '#70d99d', '#92edba'),
    'remove': ('#ffabb4', '#41242e', '#a3586b', '#592f3e', '#fc939f', '#ffb2ba'),
    'save':   ('#a3caff', '#203552', '#4b75ae', '#294873', '#91bfff', '#b0d2ff'),
    'draw':   ('#d5baff', '#35284c', '#8061b1', '#493662', '#c6a4fc', '#dbbfff'),
    'clear':  ('#ffd283', '#40311f', '#987037', '#574225', '#f4be65', '#ffd795'),
}
NEUTRAL_LIGHT = ('#343943', '#ffffff', '#c7cbd1', '#eceef1', '#454b55', '#323740')
NEUTRAL_DARK = ('#e6e9ee', '#222832', '#49505a', '#373e48', '#c5cad2', '#e4e7eb')


def action_stylesheet(dark):
    """Keep secondary actions quiet. Primary buttons have a white foreground in both themes."""
    rules = []
    focus = '#f7fafc' if dark else '#10203b'
    for role, (text, base, edge, hover, _, _) in (DARK if dark else LIGHT).items():
        solid, solid_hover = LIGHT[role][-2:]
        button = f'QPushButton[buttonRole="{role}"]'
        primary = button + '[primary=true]'
        rules.append(f"""
            {button}:enabled {{ color: {text}; background: {base}; border-color: {edge}; }}
            {button}:enabled:hover, {button}:enabled:pressed {{ background: {hover}; border-color: {text}; }}
            {primary}:enabled {{ color: white; background: {solid}; border-color: {solid}; }}
            {primary}:enabled:hover, {primary}:enabled:pressed {{ background: {solid_hover}; border-color: {solid_hover}; }}
            {button}:enabled:focus, {primary}:enabled:focus {{ border-color: {focus}; }}
        """)
    return ''.join(rules)
