import json


def load_prices():
    with open("data.json") as f:
        return json.load(f)


def total():
    return sum(load_prices().values())
