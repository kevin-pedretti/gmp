import httpx

REGISTRY_URL = "http://localhost:8001"


async def register(card: dict) -> None:
    async with httpx.AsyncClient() as client:
        resp = await client.post(f"{REGISTRY_URL}/register", json=card, timeout=5)
        resp.raise_for_status()


def register_sync(card: dict) -> None:
    with httpx.Client() as client:
        resp = client.post(f"{REGISTRY_URL}/register", json=card, timeout=5)
        resp.raise_for_status()


async def discover_agent(name: str) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{REGISTRY_URL}/agents/{name}", timeout=5)
        resp.raise_for_status()
    return resp.json()


async def discover_mcp_server(name: str) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{REGISTRY_URL}/mcp-servers/{name}", timeout=5)
        resp.raise_for_status()
    return resp.json()


async def discover_workflow(name: str) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{REGISTRY_URL}/workflows/{name}", timeout=5)
        resp.raise_for_status()
    return resp.json()


async def discover_dataset(name: str) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"{REGISTRY_URL}/datasets/{name}", timeout=5)
        resp.raise_for_status()
    return resp.json()
