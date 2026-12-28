import os, datetime as dt
from sqlalchemy import create_engine, String, Text, ForeignKey, BigInteger
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

url = os.getenv("DATABASE_URL", "sqlite:///meta.db")
engine = create_engine(url.replace("postgresql://", "postgresql+psycopg://"), pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
now = lambda: dt.datetime.now(dt.timezone.utc)

class Base(DeclarativeBase):
    id: Mapped[int] = mapped_column(primary_key=True)
    created: Mapped[dt.datetime] = mapped_column(default=now)

def fk(t): return mapped_column(ForeignKey(t + ".id"), index=True)

class User(Base):
    __tablename__ = "users"
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True)
class InstagramCase(Base):
    __tablename__ = "instagram_cases"
    user_id: Mapped[int] = fk("users")
    username: Mapped[str] = mapped_column(String(30))
    category: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="new")
class RecoveryAction(Base):
    __tablename__ = "recovery_actions"
    case_id: Mapped[int] = fk("instagram_cases"); action: Mapped[str] = mapped_column(Text)
class Appeal(Base):
    __tablename__ = "appeals"
    case_id: Mapped[int] = fk("instagram_cases"); text_en: Mapped[str] = mapped_column(Text); text_ar: Mapped[str] = mapped_column(Text)
class CaseHistory(Base):
    __tablename__ = "case_history"
    case_id: Mapped[int] = fk("instagram_cases"); event: Mapped[str] = mapped_column(Text)
class Notification(Base):
    __tablename__ = "notifications"
    user_id: Mapped[int] = fk("users"); message: Mapped[str] = mapped_column(Text); sent: Mapped[bool] = mapped_column(default=False)
class Subscription(Base):
    __tablename__ = "subscriptions"
    user_id: Mapped[int] = fk("users"); plan: Mapped[str] = mapped_column(String(20), default="free")
class Admin(Base):
    __tablename__ = "admins"
    name: Mapped[str] = mapped_column(String(50), unique=True); role: Mapped[str] = mapped_column(String(20), default="admin")
class AuditLog(Base):
    __tablename__ = "audit_logs"
    actor: Mapped[str] = mapped_column(String(50)); action: Mapped[str] = mapped_column(Text)

def init(): Base.metadata.create_all(engine)
