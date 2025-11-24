class Modes:
    CREATE = "create"
    APPEND = "append"
    RECREATE = "recreate"

    ALL = {CREATE, APPEND, RECREATE}


class Statuses:
    STARTED = "started"
    SUCCESS = "success"
    FAILED = "failed"

    ALL = {STARTED, SUCCESS, FAILED}


INT32_MAX = 2_147_483_647
HUGE_NUM_THRESHOLD = 10 ** 25
