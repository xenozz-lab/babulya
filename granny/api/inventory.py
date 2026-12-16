"""«Мои запасы» (GET/POST/DELETE /api/inventory) и справочник для поиска (GET /api/catalog)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

router = APIRouter(prefix="/api", tags=["inventory"])

ItemType = Literal["product", "agent"]


class InventoryItem(BaseModel):
    item_type: ItemType
    item_id: str


@router.get("/catalog")
def catalog(request: Request, type: ItemType = "product", q: str = "") -> list[dict]:
    """Справочник продуктов или средств с поиском по названию и синонимам."""
    return request.app.state.repository.catalog(type, q)


@router.get("/inventory")
def get_inventory(request: Request) -> list[dict]:
    return request.app.state.repository.list_inventory()


@router.post("/inventory", status_code=201)
def add_inventory(item: InventoryItem, request: Request) -> dict:
    repo = request.app.state.repository
    if not repo.item_exists(item.item_type, item.item_id):
        raise HTTPException(status_code=404, detail="Такой позиции нет в справочнике")
    repo.add_inventory(item.item_type, item.item_id)
    repo.log_action("api", "inventory_change", {"op": "add", **item.model_dump()})
    return {"status": "ok", **item.model_dump()}


@router.delete("/inventory")
def remove_inventory(
    request: Request, item_type: ItemType | None = None, item_id: str | None = None
) -> dict:
    """Удаляет позицию; без параметров очищает все запасы."""
    repo = request.app.state.repository
    if bool(item_type) != bool(item_id):
        raise HTTPException(status_code=422, detail="Укажите item_type и item_id вместе или ничего")
    removed = repo.remove_inventory(item_type, item_id)
    repo.log_action("api", "inventory_change", {"op": "remove" if item_id else "clear", "count": removed})
    return {"status": "ok", "removed": removed}
