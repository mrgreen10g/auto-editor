"""Aggregate Uzbek football language weights. See scripts/train_uz_language.py."""
CUES = {
    ('birinchi', 'gol'): 2,
    ("bo'lib", 'gol'): 6,
    ('chiqishga', 'majbur'): 3,
    ('gol', "bo'lishi"): 13,
    ('gol', 'kerak'): 4,
    ('ham', 'gol'): 2,
    ('hisobida', "mag'lub"): 2,
    ('ikkala', 'jamoa'): 3,
    ("o'z", 'maydonida'): 9,
    ('oldinga', 'chiqishga'): 2,
}
SPELLINGS = {
    "ma'lub": ("mag'lub", 6),
    'oyinda': ("o'yinda", 6),
    'oyini': ("o'yini", 2),
    'sabli': ('sababli', 8),
}
