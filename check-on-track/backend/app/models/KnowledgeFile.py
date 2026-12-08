# app/mongodb_models/knowledge_file.py
from datetime import datetime
from mongoengine import Document, StringField, DateTimeField, IntField

class KnowledgeFile(Document):
    meta = {
        'collection': 'knowledge_files',
        'indexes': [
            'company_id',
            'uploader_id',
            {'fields': ['upload_time'], 'expireAfterSeconds': 2592000}  # 可选自动过期
        ]
    }
    
    original_filename = StringField(required=True, max_length=255)
    stored_filename = StringField(required=True, unique=True, max_length=255)
    file_path = StringField(required=True, max_length=500)
    company_id = IntField(required=True)
    uploader_id = IntField(required=True)
    upload_time = DateTimeField(default=datetime.utcnow)