from fastapi import FastAPI, HTTPException
from sqlalchemy import text
from app.core.database import engine

app = FastAPI()

@app.get("/health")
async def health_check():
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "healthy"}
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Database unreachable"
        )