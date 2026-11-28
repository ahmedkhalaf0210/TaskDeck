# -*- coding: utf-8 -*-
"""ألوان الوضعين الداكن والفاتح وأحجام الخط."""

ACCENTS = {"برتقالي": "#ff9420", "أزرق": "#3ea6ff", "أخضر": "#3ecf8e", "بنفسجي": "#a98bff"}
MODES = {"dark": "داكن", "light": "فاتح"}
FONTS = {"small": ("صغير", 0.9), "normal": ("عادي", 1.0),
         "large": ("كبير", 1.15), "xlarge": ("كبير جداً", 1.3)}
WIDTH_RANGE = (300, 520)
OPACITY_RANGE = (60, 100)
ON_ACCENT = "#1d1e21"

_KEYS = ("bg panel inset surface border border2 text text2 muted faint button tab sel hover sep "
         "dim seg_off subtext note_bg note_text late late_bg overlay focus").split()
_DARK = ("#1d1e21 #2b2d31 #141517 #232428 #34363b #4a4d53 #e6e7e9 #c9cbcf #8b8e94 #74777d "
         "#35373c #303237 #383b41 #2c2e33 #303237 #55585e #303338 #d3d5d8 #1a1b1e #a9acb2 "
         "#ff5d5d #3a2224 rgba(10,11,12,205) #ffffff").split()
_LIGHT = ("#eef0f3 #e2e5ea #ffffff #ffffff #cfd3da #a9aeb8 #1f2227 #34383f #5b6069 #868b94 "
          "#dde0e6 #d6dae1 #dfe6f0 #eff2f6 #e4e6ea #adb2bc #dcdfe5 #2e3137 #eef1f5 #4b4f57 "
          "#c62828 #ffe3e3 rgba(70,76,88,170) #1f2227").split()
PALETTES = {"dark": dict(zip(_KEYS, _DARK)), "light": dict(zip(_KEYS, _LIGHT))}
