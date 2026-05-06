from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
#from passlib.context import CryptContext
import bcrypt
from jose import JWTError, jwt
from datetime import datetime, timedelta

import models, schemas
from database import engine, get_db
from fastapi.staticfiles import StaticFiles

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Моя Соцсеть")


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")

SECRET_KEY = "super_secret_key_for_lab_work"
ALGORITHM = "HS256"

def verify_password(plain_password: str, hashed_password: str):
    return bcrypt.checkpw(
        plain_password.encode('utf-8'), 
        hashed_password.encode('utf-8')
    )

def get_password_hash(password: str):
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode('utf-8'), salt)
    return hashed.decode('utf-8')

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=60)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный токен")
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = db.query(models.User).filter(models.User.username == username).first()
    if user is None:
        raise credentials_exception
    
    user.last_seen = datetime.utcnow()
    db.commit()
    return user

# ==========================================
# 1. РЕГИСТРАЦИЯ И АВТОРИЗАЦИЯ
# ==========================================

@app.post("/register", response_model=schemas.UserResponse)
def register(user: schemas.UserCreate, db: Session = Depends(get_db)):
    db_user_name = db.query(models.User).filter(models.User.username == user.username).first()
    if db_user_name:
        raise HTTPException(status_code=400, detail="Имя пользователя уже занято")
    
    db_user_email = db.query(models.User).filter(models.User.email == user.email).first()
    if db_user_email:
        raise HTTPException(status_code=400, detail="Этот Email уже зарегистрирован")
    
    hashed_pwd = get_password_hash(user.password)
    new_user = models.User(username=user.username, email=user.email, hashed_password=hashed_pwd)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user

@app.post("/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Неверный логин или пароль")
    
    access_token = create_access_token(data={"sub": user.username})
    return {"access_token": access_token, "token_type": "bearer"}

# ==========================================
# 2. ПРОФИЛЬ И ПОИСК
# ==========================================

@app.get("/users/me", response_model=schemas.UserResponse)
def read_users_me(current_user: models.User = Depends(get_current_user)):
    return current_user

@app.put("/users/me", response_model=schemas.UserResponse)
def update_profile(user_update: schemas.UserUpdate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user_update.bio:
        current_user.bio = user_update.bio
    if user_update.email:
        current_user.email = user_update.email
    db.commit()
    db.refresh(current_user)
    return current_user

@app.get("/users/search", response_model=list[schemas.UserResponse])
def search_users(username: str, db: Session = Depends(get_db)):
    users = db.query(models.User).filter(models.User.username.contains(username)).all()
    return users

@app.get("/users/online", response_model=list[schemas.UserResponse])
def get_online_users(db: Session = Depends(get_db)):
    # Онлайн - это те, кто делал запросы последние 5 минут
    five_mins_ago = datetime.utcnow() - timedelta(minutes=5)
    users = db.query(models.User).filter(models.User.last_seen >= five_mins_ago).all()
    return users

# ==========================================
# 3. ПОСТЫ, ПОДПИСКИ, РЕАКЦИИ И ЛЕНТА
# ==========================================

def format_posts(posts_list, current_user):
    result = []
    for p in posts_list:
        result.append({
            "id": p.id,
            "title": p.title,
            "content": p.content,
            "created_at": p.created_at.isoformat(),
            "author_id": p.author_id,
            "author_username": p.author.username,
            "likes_count": len(p.liked_by),
            "is_liked": current_user in p.liked_by
        })
    return result

@app.post("/posts")
def create_post(post: schemas.PostCreate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    new_post = models.Post(title=post.title, content=post.content, author_id=current_user.id)
    db.add(new_post)
    db.commit()
    return {"message": "Пост создан!"}

@app.put("/posts/{post_id}")
def edit_post(post_id: int, post_data: schemas.PostCreate, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    post = db.query(models.Post).filter(models.Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Пост не найден")
    if post.author_id != current_user.id:
        raise HTTPException(status_code=403, detail="Вы можете редактировать только свои посты")
    
    post.title = post_data.title
    post.content = post_data.content
    db.commit()
    return {"message": "Пост обновлен"}

@app.post("/users/{user_id}/follow")
def follow_user(user_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    user_to_follow = db.query(models.User).filter(models.User.id == user_id).first()
    if not user_to_follow or user_to_follow == current_user:
        raise HTTPException(status_code=400, detail="Ошибка подписки")
    
    if user_to_follow in current_user.following:
        current_user.following.remove(user_to_follow)
        msg = f"Вы отписались от {user_to_follow.username}"
    else:
        current_user.following.append(user_to_follow)
        msg = f"Вы подписались на {user_to_follow.username}"
    db.commit()
    return {"message": msg}

@app.post("/posts/{post_id}/react")
def react_to_post(post_id: int, current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    post = db.query(models.Post).filter(models.Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Пост не найден")
    
    if current_user in post.liked_by:
        post.liked_by.remove(current_user)
    else:
        post.liked_by.append(current_user)
    db.commit()
    return {"message": "Реакция обновлена"}

@app.get("/feed/all")
def get_all_posts(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    posts = db.query(models.Post).order_by(models.Post.created_at.desc()).all()
    return format_posts(posts, current_user)

@app.get("/feed/my")
def get_my_posts(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    posts = db.query(models.Post).filter(models.Post.author_id == current_user.id).order_by(models.Post.created_at.desc()).all()
    return format_posts(posts, current_user)

@app.get("/feed/following")
def get_following_feed(current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    followed_ids = [u.id for u in current_user.following]
    posts = db.query(models.Post).filter(models.Post.author_id.in_(followed_ids)).order_by(models.Post.created_at.desc()).all()
    return format_posts(posts, current_user)

app.mount("/", StaticFiles(directory="static", html=True), name="static")