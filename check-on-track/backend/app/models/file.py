from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from app.models.base import Base

class KnowledgeFile(Base):
    __tablename__ = "knowledge_files"
    
    id = Column(Integer, primary_key=True, index=True)
    filename = Column(String(100))
    file_path = Column(String(200))
    company_id = Column(Integer, ForeignKey("companies.id"))
    uploader_id = Column(Integer, ForeignKey("users.id"))
    upload_time = Column(DateTime)