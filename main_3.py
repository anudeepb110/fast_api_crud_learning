from fastapi import FastAPI, status, HTTPException, Depends
from pydantic import BaseModel
from typing import List
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy import Column, Integer, String
from sqlalchemy import select, delete, update
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from passlib.context import CryptContext
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from fastapi import Request, Response
import uuid
import time

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


DATABASE_URL = "postgresql+asyncpg://admin:password@local-rds.orb.local/items"
engine = create_async_engine(DATABASE_URL, echo=True)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
Base = declarative_base()


class ItemModel(Base):
    __tablename__ = "items"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, index=True)
    description = Column(String)


class UsersModel(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, nullable=False, index=True)
    password = Column(String, nullable=False, index=True)


class ItemCreate(BaseModel):
    title: str
    description: str


class ItemResponse(ItemCreate):
    id: int

    class Config:
        from_attributes = True


class UserRegistrationRequest(BaseModel):
    username: str
    password: str


security = HTTPBasic()


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session


async def authenticate_user(credentials: HTTPBasicCredentials = Depends(security),
                            db: AsyncSession = Depends(get_db)) -> str:
    query = select(UsersModel).filter(UsersModel.username == credentials.username)
    res = await db.execute(query)
    user = res.scalars().first()
    # Raises 401 if user is missing OR password DOES NOT match
    if not user or not verify_password(credentials.password, user.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Basic"},
        )

    return user.username


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get('X-Request-ID', str(uuid.uuid4()))
        request.state.request_id = request_id
        st = time.perf_counter()
        response = await call_next(request)
        et = time.perf_counter()
        tot_time = et - st
        response.headers['X-Request-ID'] = request_id
        response.headers['X-Process-Time'] = f'{tot_time:.4f}s'
        return response


app = FastAPI()
app.add_middleware(RequestIDMiddleware)

origins = [
    "http://localhost:3000",  # React / Next.js dev server
    "http://localhost:8080",  # Vue / Angular dev server
    "http://127.0.0.1:3000",
    # "https://yourdomain.com",   # Production frontend URL
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,  # Allowed origin URLs
    allow_credentials=True,  # Allow cookies/headers like Authorization
    allow_methods=["*"],  # Allowed HTTP methods (GET, POST, PUT, DELETE, etc.)
    allow_headers=["*"],  # Allowed HTTP headers
    expose_headers=["X-Request-ID", "X-Process-Time"],  # Expose custom headers to browser JS
)

# Add your custom middleware after CORS
app.add_middleware(RequestIDMiddleware)


@app.post("/users/register", status_code=status.HTTP_201_CREATED)
async def register_user(user_data: UserRegistrationRequest, db: AsyncSession = Depends(get_db)):
    query = select(UsersModel).filter(UsersModel.username == user_data.username)
    res = await db.execute(query)
    user = res.scalars().first()
    if user:
        raise HTTPException(status_code=400, detail="User already exists")
    user = UsersModel(username=user_data.username, password=hash_password(user_data.password))
    db.add(user)
    await db.commit()
    return {"message": f"User {user_data.username} created successfully"}


@app.get("/items", response_model=List[ItemResponse], status_code=status.HTTP_200_OK)
async def get_all_items(db: AsyncSession = Depends(get_db), user: str = Depends(authenticate_user)):
    query = select(ItemModel)
    res = await db.execute(query)
    return res.scalars().all()


@app.get("/item/{item_id}", response_model=ItemResponse, status_code=status.HTTP_200_OK)
async def get_item(item_id: int, db: AsyncSession = Depends(get_db), user: str = Depends(authenticate_user)):
    query = select(ItemModel).where(ItemModel.id == item_id)
    res = await db.execute(query)
    resp = res.scalars().first()
    if not resp:
        raise HTTPException(status_code=404, detail="Item not found")
    return resp


@app.post("/item", response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
async def create_item(item: ItemCreate, db: AsyncSession = Depends(get_db), user: str = Depends(authenticate_user)):
    new_item = ItemModel(**item.model_dump())
    db.add(new_item)
    await db.commit()
    await db.refresh(new_item)
    return new_item


@app.delete("/item/{item_id}", status_code=status.HTTP_202_ACCEPTED)
async def delete_item(item_id: int, db: AsyncSession = Depends(get_db), user: str = Depends(authenticate_user)):
    item = await db.get(ItemModel, item_id)
    if not item:
        raise HTTPException(status_code=400, detail="Item not found")
    await db.delete(item)
    await db.commit()


@app.put("/item/{item_id}", response_model=ItemResponse, status_code=status.HTTP_200_OK)
async def put_item(item_id: int, data: ItemCreate, db: AsyncSession = Depends(get_db),
                   user: str = Depends(authenticate_user)):
    item = await db.get(ItemModel, item_id)
    if not item:
        raise HTTPException(status_code=400, detail="Item not found")
    for k, v in data.model_dump().items():
        setattr(item, k, v)

    await db.commit()
    await db.refresh(item)
    return item
