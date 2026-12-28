from fastapi import APIRouter, Request, Response

router = APIRouter(prefix="/health")


@router.get("/live")
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(
    request: Request, response: Response
) -> dict[str, str | dict[str, bool]]:
    checks = await request.app.state.dependencies.checks()
    healthy = all(checks.values())
    response.status_code = 200 if healthy else 503
    return {"status": "ok" if healthy else "degraded", "checks": checks}
