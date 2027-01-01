import json


def to_json(data):
    return json.dumps(data)


def notify(message):
    print(message)
