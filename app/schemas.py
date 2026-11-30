from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(max_length=2000)
    history: List[ChatTurn] = Field(default_factory=list, max_length=12)


class ChatResponse(BaseModel):
    reply: str
    status: str = "success"
    card: Optional[Dict[str, Any]] = None


class DraftRecommendRequest(BaseModel):
    role: str = Field(default="POSITION_1", max_length=32)
    allies: List[str] = Field(default_factory=list, max_length=4)
    enemies: List[str] = Field(default_factory=list, max_length=5)


class HeroStatItem(BaseModel):
    hero_id: int
    hero_name: Optional[str] = None
    win_rate: Optional[float] = None
    match_count: Optional[int] = None
    win_count: Optional[int] = None
    recorded_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ScraperResponse(BaseModel):
    status: str
    message: str
    updated_count: int


class HealthResponse(BaseModel):
    status: str
    database: str
    version: str
