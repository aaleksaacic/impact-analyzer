from typing import Optional

from shop import OrderRepo, utils
from shop.models import Order
from shop.utils import notify as send


class OrderService:
    def __init__(self, repo: OrderRepo, backup: Optional[OrderRepo] = None):
        self.repo = repo
        self.backup = backup

    def create(self, price):
        order = Order(1, price)
        self.repo.save(order)
        self.backup.save(order)
        self.repo.write("done")
        self.finish(order)
        return order

    def finish(self, order):
        send("created")
        utils.notify("finished")
        order.refresh()


def notify_all(send, messages):
    for message in messages:
        send(message)
