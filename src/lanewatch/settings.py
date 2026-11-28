from datetime import datetime

TITLE = '泳馆水质复采排班'
MODEL_LABEL = '正则逻辑回归'
TARGET_NAME = '复采偏离概率'
CLASSIFIER = True
TARGET_MAX = 1
HIGH_FIRST = True
QUANTILE = None
EXPOSURE_LIMIT = 0.6
SIGNALS = (('turbidity', '浑浊读数/NTU', 0.0, 4.0), ('visits', '当班进场/人', 7.0, 190.0), ('hours_since', '距上次采样/小时', 1.0, 28.0))
COHORTS = ('训练池', '浅水教学池', '竞赛池')
CROSS_FIELDS = (0, 1)
MIN_GROUP = 6
CHANNELS = ('留样窗', '双人复核席', '通用签样位')
CHANNEL_LIMITS = (10, 9, 9)
CAPACITY_LABEL = '留样窗'
AREA_LIMIT = 2
MAX_AREA_SHARES = {}
DEFAULT_BUDGET = 20
HISTORIC_SNAPSHOT_HOURS = 1
EMBARGO_HOURS = 48
VALIDATION_START = datetime.fromisoformat('2026-09-16T00:00:00+00:00')
EVALUATION_END = datetime.fromisoformat('2026-10-10T00:00:00+00:00')
FREEZE = datetime.fromisoformat('2026-10-15T12:00:00+00:00')
