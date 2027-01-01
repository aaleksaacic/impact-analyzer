from .utils import to_json


class BaseRepo:
    def __init__(self, path):
        self.path = path

    def save(self, item):
        self.write(to_json(item))

    def write(self, text):
        print(text)


class OrderRepo(BaseRepo):
    def __init__(self, path):
        super().__init__(path)
        self.count = 0

    def save(self, item):
        self.count += 1
        super().save(item)

    @classmethod
    def default(cls):
        return cls("orders.json")
