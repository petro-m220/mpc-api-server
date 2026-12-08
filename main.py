from datetime import datetime, timezone
from enum import Enum
from typing import List, Optional
import uuid

from fastapi import FastAPI, Header, HTTPException, Query, Security, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

app = FastAPI(
    title="MaryP's Cheesecake API (MPC)",
    version="1.0.0",
    description="REST API кондитерской студийных чизкейков MaryP's Cheesecake. Позволяет просматривать витрину десертов, оформлять предзаказы и отслеживать этапы выпечки.",
)

# Разрешаем запросы с любых доменов (чтобы песочница в Docusaurus работала в браузере)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer(auto_error=False)
VALID_TOKEN = "mpc_test_cheesecake_2026"


def verify_token(credentials: Optional[HTTPAuthorizationCredentials] = Security(security)):
    if not credentials or credentials.credentials != VALID_TOKEN:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "ERR_INVALID_TOKEN",
                "message": f"Неверный или отсутствующий API-ключ. Используйте тестовый токен: {VALID_TOKEN}",
            },
        )
    return credentials.credentials


@app.get("/", include_in_schema=False)
def root():
    return {
        "service": "MaryP's Cheesecake API (MPC)",
        "status": "running",
        "docs": "/docs"
    }

# --- Модели данных ---


class Flavor(str, Enum):
    classic = "classic"
    berry = "berry"
    chocolate = "chocolate"
    nutty = "nutty"


class OrderStatus(str, Enum):
    accepted = "accepted"
    baking = "baking"
    decorating = "decorating"
    ready_for_pickup = "ready_for_pickup"
    canceled = "canceled"


class Cheesecake(BaseModel):
    id: str = Field(..., example="cake_ny_classic")
    name: str = Field(..., example="Классический Нью-Йорк")
    flavor: Flavor
    weight_grams: int = Field(..., example=1400)
    price_rub: int = Field(..., example=3200)
    description: str = Field(
        ..., example="Нежный сливочный чизкейк на песочной основе из домашнего сабле с мадагаскарской ванилью.")
    in_stock: bool = Field(..., example=True)


class CreateOrderRequest(BaseModel):
    cheesecake_id: str = Field(..., example="cake_pistachio_raspberry")
    customer_name: str = Field(..., min_length=2,
                               max_length=100, example="Анна Смирнова")
    customer_phone: str = Field(...,
                                pattern=r"^\+7\d{10}$", example="+79991234567")
    delivery_comment: Optional[str] = Field(
        None, max_length=250, example="Написать на открытке: С днем рождения!")


class Order(BaseModel):
    id: str = Field(..., example="ord_8f7e6d5c")
    cheesecake_id: str
    cheesecake_name: str
    status: OrderStatus
    total_rub: int
    customer_name: str
    customer_phone: str
    delivery_comment: Optional[str] = None
    created_at: str


# --- Хранилище в памяти (предзаполненное меню) ---

MENU: List[Cheesecake] = [
    Cheesecake(
        id="cake_ny_classic",
        name="Классический Нью-Йорк",
        flavor=Flavor.classic,
        weight_grams=1400,
        price_rub=3200,
        description="Эталонный сливочный чизкейк на рассыпчатой песочной основе с натуральной бурбонской ванилью.",
        in_stock=True,
    ),
    Cheesecake(
        id="cake_pistachio_raspberry",
        name="Фисташка — Малина",
        flavor=Flavor.nutty,
        weight_grams=1550,
        price_rub=3900,
        description="Чизкейк на пасте из иранской фисташки с прослойкой из свежего малинового конфи.",
        in_stock=True,
    ),
    Cheesecake(
        id="cake_san_sebastian",
        name="Баскский Сан-Себастьян",
        flavor=Flavor.chocolate,
        weight_grams=1300,
        price_rub=3400,
        description="Обожженный карамельный чизкейк с кремовой сердцевиной и соусом из бельгийского темного шоколада.",
        in_stock=True,
    ),
    Cheesecake(
        id="cake_berry_velvet",
        name="Черничный бархат",
        flavor=Flavor.berry,
        weight_grams=1450,
        price_rub=3500,
        description="Двухслойный чизкейк с пюре лесной черники и легким лимонным послевкусием.",
        in_stock=False,
    ),
]

ORDERS_DB = {
    "ord_demo_new": Order(
        id="ord_demo_new",
        cheesecake_id="cake_ny_classic",
        cheesecake_name="Классический Нью-Йорк",
        status=OrderStatus.accepted,
        total_rub=3200,
        customer_name="Мария Петрова",
        customer_phone="+79991234567",
        delivery_comment="Демо-заказ в статусе accepted (можно получить и отменить через API)",
        created_at="2026-12-08T09:00:00Z",
    ),
    "ord_demo_baking": Order(
        id="ord_demo_baking",
        cheesecake_id="cake_san_sebastian",
        cheesecake_name="Баскский Сан-Себастьян",
        status=OrderStatus.baking,
        total_rub=3400,
        customer_name="Демо Клиент",
        customer_phone="+79001112233",
        delivery_comment="Тестовый заказ, который уже в духовке (для проверки ошибки 409 при отмене)",
        created_at="2026-12-08T08:00:00Z",
    ),
}
IDEMPOTENCY_CACHE = {}


# --- Эндпоинты API ---

@app.get("/v1/cheesecakes", tags=["Menu"], summary="Получить каталог чизкейков")
def list_cheesecakes(
    flavor: Optional[Flavor] = Query(
        None, description="Фильтр по вкусовому профилю"),
    limit: int = Query(
        10, ge=1, le=50, description="Количество позиций на странице"),
    offset: int = Query(0, ge=0, description="Смещение от начала списка"),
    token: str = Depends(verify_token),
):
    items = [c for c in MENU if flavor is None or c.flavor == flavor]
    paginated = items[offset: offset + limit]
    return {
        "data": paginated,
        "pagination": {"total": len(items), "limit": limit, "offset": offset},
    }


@app.get("/v1/cheesecakes/{cheesecake_id}", response_model=Cheesecake, tags=["Menu"], summary="Получить детали чизкейка")
def get_cheesecake(cheesecake_id: str, token: str = Depends(verify_token)):
    for cake in MENU:
        if cake.id == cheesecake_id:
            return cake
    raise HTTPException(
        status_code=404,
        detail={"code": "ERR_CAKE_NOT_FOUND",
                "message": f"Чизкейк с ID '{cheesecake_id}' не найден в меню."},
    )


@app.post("/v1/orders", response_model=Order, status_code=201, tags=["Orders"], summary="Оформить заказ на чизкейк")
def create_order(
    payload: CreateOrderRequest,
    idempotency_key: Optional[str] = Header(
        None, description="UUID ключа идемпотентности для защиты от дублей"),
    token: str = Depends(verify_token),
):
    if idempotency_key and idempotency_key in IDEMPOTENCY_CACHE:
        return IDEMPOTENCY_CACHE[idempotency_key]

    selected_cake = next(
        (c for c in MENU if c.id == payload.cheesecake_id), None)
    if not selected_cake:
        raise HTTPException(
            status_code=404,
            detail={"code": "ERR_CAKE_NOT_FOUND",
                    "message": "Указанный чизкейк не существует."},
        )
    if not selected_cake.in_stock:
        raise HTTPException(
            status_code=409,
            detail={"code": "ERR_OUT_OF_STOCK",
                    "message": f"Чизкейк «{selected_cake.name}» временно недоступен для заказа."},
        )

    order_id = f"ord_{uuid.uuid4().hex[:8]}"
    new_order = Order(
        id=order_id,
        cheesecake_id=selected_cake.id,
        cheesecake_name=selected_cake.name,
        status=OrderStatus.accepted,
        total_rub=selected_cake.price_rub,
        customer_name=payload.customer_name,
        customer_phone=payload.customer_phone,
        delivery_comment=payload.delivery_comment,
        created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    ORDERS_DB[order_id] = new_order
    if idempotency_key:
        IDEMPOTENCY_CACHE[idempotency_key] = new_order
    return new_order


@app.get("/v1/orders/{order_id}", response_model=Order, tags=["Orders"], summary="Проверить статус заказа")
def get_order(order_id: str, token: str = Depends(verify_token)):
    if order_id not in ORDERS_DB:
        raise HTTPException(
            status_code=404,
            detail={"code": "ERR_ORDER_NOT_FOUND",
                    "message": f"Заказ '{order_id}' не найден."},
        )
    return ORDERS_DB[order_id]


@app.post("/v1/orders/{order_id}/cancel", response_model=Order, tags=["Orders"], summary="Отменить заказ")
def cancel_order(order_id: str, token: str = Depends(verify_token)):
    if order_id not in ORDERS_DB:
        raise HTTPException(
            status_code=404,
            detail={"code": "ERR_ORDER_NOT_FOUND",
                    "message": f"Заказ '{order_id}' не найден."},
        )
    order = ORDERS_DB[order_id]
    if order.status != OrderStatus.accepted:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "ERR_BAKING_ALREADY_STARTED",
                "message": f"Невозможно отменить заказ в статусе '{order.status}': чизкейк уже передан в цех выпечки.",
            },
        )
    order.status = OrderStatus.canceled
    return order
