from promenade import BLOCK, make

PARAMS = {**BLOCK, "packed": True, "swap": False, "fault": "", "strict": False}


def build(p):
    return make("arcade", p, reverse=False)
