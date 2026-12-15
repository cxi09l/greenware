from promenade import BLOCK, make

PARAMS = {**BLOCK, "packed": True, "swap": False, "fault": "", "strict": False}


def build(p):
    return make("kiosk", p, reverse=True)
