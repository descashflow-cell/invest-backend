from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.dependencies.auth import get_current_user
from app.utils.investment import (
    manage_list_and_add,
    retrieve_investment_csv,
    retrieve_investment_xlsx,
)

router = APIRouter()


@router.post("/retrieve-investment/{source}")
async def retrieve_investment(source: str, file: UploadFile = File(...), user=Depends(get_current_user)):
    file_bytes = await file.read()
    try:
        if source == "trade-republic":
            investments_list = retrieve_investment_csv(file_bytes)
        elif source == "saxo":
            investments_list = retrieve_investment_xlsx(file_bytes)
        else:
            raise HTTPException(status_code=400, detail="Unsupported source")

        filtered_list = await manage_list_and_add(user, investments_list)

        return {"investments": filtered_list}
    except Exception as e:
        print(f"Error retrieving investment from source {source}: {e}")
        raise HTTPException(status_code=400, detail=str(e))
