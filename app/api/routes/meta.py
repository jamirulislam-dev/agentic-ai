"""Read-only metadata endpoints for client discovery."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import get_container, require_api_key
from app.api.schemas import ToolInfoResponse, ToolListResponse
from app.bootstrap import ApplicationContainer

router = APIRouter(
    prefix="/v1",
    tags=["metadata"],
    dependencies=[Depends(require_api_key)],
)


@router.get("/tools", response_model=ToolListResponse)
async def list_tools(
    container: Annotated[ApplicationContainer, Depends(get_container)],
) -> ToolListResponse:
    """Return safe public metadata (name and description) for registered tools."""
    tools = [
        ToolInfoResponse(name=tool.name, description=tool.description or "")
        for tool in container.tool_registry.list_tools()
    ]
    return ToolListResponse(tools=tools)
