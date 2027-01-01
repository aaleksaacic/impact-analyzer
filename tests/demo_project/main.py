import shop.repo
from shop.service import OrderService


def build():
    repo = shop.repo.OrderRepo("orders.json")
    return OrderService(repo)


def run():
    service = OrderService(shop.OrderRepo.default())
    service.create(10)
    service.create(20)
    build().create(30)
