from fastapi import FastAPI, Depends, status, HTTPException, Request, Response
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy import Select, Column, String, Integer
from pydantic import BaseModel
from typing import List
from passlib.context import CryptContext
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from uuid import uuid4
import time

db_url = "postgresql+asyncpg://admin:password@local-rds.orb.local/items"
engine = create_async_engine(db_url, echo=True)
session_maker = sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
Base = declarative_base()

app = FastAPI()
pd_encrypt = CryptContext(schemes='bcrypt', deprecated='auto')
security = HTTPBasic()


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get('X-Request-ID', str(uuid4()))
        st = time.time()
        response = await call_next(request)
        tt = time.time() - st
        response.headers['X-Request-ID'] = request_id
        response.headers['X-Time-Taken'] = f'{tt:.4f}s'
        return response


app.add_middleware(RequestIDMiddleware)


async def get_db_conn():
    async with session_maker() as session:
        yield session


class ItemsModel(Base):
    __tablename__ = 'items'
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True)
    description = Column(String)


class UserModel(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, index=True)
    password = Column(String)


class ItemRequest(BaseModel):
    title: str
    description: str


class ItemResponse(ItemRequest):
    id: int


def hash_password(pd: str) -> str:
    return pd_encrypt.hash(pd)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pd_encrypt.verify(plain_password, hashed_password)


async def authenticate_user(credentials: HTTPBasicCredentials = Depends(security),
                            db: AsyncSession = Depends(get_db_conn)) -> str:
    query = Select(UserModel).filter(UserModel.username == credentials.username)
    res = await db.execute(query)
    user = res.scalars().first()
    if not user or not verify_password(credentials.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Basic"},
        )
    return user.username


@app.get(path='/items', response_model=List[ItemResponse], status_code=status.HTTP_200_OK)
async def get_all_items(db: AsyncSession = Depends(get_db_conn), username: str = Depends(authenticate_user)):
    query = Select(ItemsModel).order_by(-ItemsModel.id)
    res = await db.execute(query)
    return res.scalars().all()


@app.get(path='/item/{item_id}', response_model=ItemResponse, status_code=status.HTTP_200_OK)
async def get_item(item_id: int, db: AsyncSession = Depends(get_db_conn), username: str = Depends(authenticate_user)):
    item = await db.get(ItemsModel, item_id)

    if not item:
        raise HTTPException(status_code=404, detail='Item not found')

    return item


@app.post(path='/item', response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
async def post_item(data: ItemRequest, db: AsyncSession = Depends(get_db_conn),
                    username: str = Depends(authenticate_user)):
    item = ItemsModel(**data.model_dump())
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


@app.delete(path='/item/{item_id}', status_code=status.HTTP_202_ACCEPTED)
async def delete_item(item_id: int, db: AsyncSession = Depends(get_db_conn),
                      username: str = Depends(authenticate_user)):
    item = await db.get(ItemsModel, item_id)

    if not item:
        raise HTTPException(status_code=404, detail='Item not found')

    await db.delete(item)
    await db.commit()


@app.put(path='/item/{item_id}', response_model=ItemResponse, status_code=status.HTTP_202_ACCEPTED)
async def put_item(item_id: int, data: ItemRequest, db: AsyncSession = Depends(get_db_conn),
                   username: str = Depends(authenticate_user)):
    item = await db.get(ItemsModel, item_id)
    if not item:
        raise HTTPException(status_code=400, detail='Item not found')

    for k, v in data.model_dump().items():
        setattr(item, k, v)
    await db.commit()
    await db.refresh(item)
    return item
