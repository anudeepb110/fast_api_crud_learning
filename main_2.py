from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows any frontend website to access your API
    allow_credentials=True,
    allow_methods=["*"],  # Allows GET, POST, PUT, DELETE
    allow_headers=["*"],
)

db_items = [
    {"id": 1, "title": "First Item", "description": "This is a simple item"},
    {"id": 2, "title": "Second Item", "description": "Another simple item"}
]

class ItemCreate(BaseModel):
    title:str
    description:str

class ItemResponse(ItemCreate):
    id:int


@app.get('/items/',response_model=List[ItemResponse],status_code=status.HTTP_200_OK)
def read_items():
    return db_items


@app.post('/items/',response_model=ItemResponse,status_code=status.HTTP_201_CREATED)
def post_item(item: ItemCreate):
    new_id = len(db_items) + 1 if db_items else 1
    new_item = {'id':new_id, **item.model_dump()}
    db_items.append(new_item)
    return new_item


@app.get('/item/{item_id}',response_model=ItemResponse)
def read_item(item_id : int):
    for item in db_items:
        if item.get('id') == item_id:
            return item
    raise HTTPException(status_code=404,detail='Item not found')



